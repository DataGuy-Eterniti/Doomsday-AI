"""Official US Treasury OFAC SDN list: bounded download and Bitcoin (XBT) address extraction.

Source: the OFAC Sanctions List Service (``sanctionslistservice.ofac.treas.gov``), which serves the
Specially Designated Nationals (SDN) list in the classic ``SDN.XML`` format. ``www.treasury.gov/ofac/downloads/sdn.xml``
redirects there.

Safety and evidence rules:
* GET only; HTTPS only; allow-listed hosts (also enforced on every redirect hop).
* Streamed with a hard byte cap (default 50 MB): the download aborts rather than exceed it.
* Raw bytes are SHA-256 hashed; the publish date, record count and response headers are recorded.
* A listed address is a **screening hit for analyst review**, never a determination of wrongdoing.
"""

from __future__ import annotations

import hashlib
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlparse

import requests

from src.connectors.bitcoin import validate_address

OFAC_SDN_XML_URL = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.XML"
ALLOWED_OFAC_HOSTS = frozenset({
    "sanctionslistservice.ofac.treas.gov", "www.treasury.gov", "ofac.treasury.gov",
    # The Sanctions List Service answers with a short-lived pre-signed URL on OFAC's own GovCloud bucket.
    "wc2h-sls-prod-public-published.s3.us-gov-west-1.amazonaws.com",
})
XBT_ID_TYPE = "Digital Currency Address - XBT"
DEFAULT_MAX_BYTES = 50 * 1024 * 1024
USER_AGENT = "doomsdayai-research/0.1 (read-only; bounded)"


class OfacDownloadError(RuntimeError):
    pass


@dataclass
class OfacDownload:
    url: str
    final_url: str
    status: int
    sha256: str
    size_bytes: int
    headers: dict[str, str]
    hops: list[str] = field(default_factory=list)
    content: bytes = field(default=b"", repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if k != "content"}


def redact_url(url: str) -> str:
    """Scheme, host and path only: pre-signed URLs carry temporary tokens that must never be recorded."""
    p = urlparse(url)
    return f"{p.scheme}://{p.hostname}{p.path}" + ("?[query redacted]" if p.query else "")


def _check_url(url: str) -> None:
    p = urlparse(url)
    if p.scheme != "https" or p.hostname not in ALLOWED_OFAC_HOSTS:
        raise OfacDownloadError(f"refusing non-allow-listed URL: {redact_url(url)}")


def download_sdn_xml(url: str = OFAC_SDN_XML_URL, *, max_bytes: int = DEFAULT_MAX_BYTES,
                     session: Any = None, timeout_s: float = 120.0, max_redirects: int = 3) -> OfacDownload:
    """GET the SDN XML with manual, allow-listed redirects and a hard size cap."""
    sess = session or requests.Session()
    hops: list[str] = []
    current = url
    for _ in range(max_redirects + 1):
        _check_url(current)
        hops.append(redact_url(current))
        resp = sess.get(current, timeout=timeout_s, stream=True, allow_redirects=False,
                        headers={"User-Agent": USER_AGENT, "Accept": "text/xml,application/xml"})
        if resp.status_code in (301, 302, 303, 307, 308):
            loc = resp.headers.get("Location")
            resp.close()
            if not loc:
                raise OfacDownloadError("redirect without Location")
            current = urljoin(current, loc)
            continue
        if resp.status_code != 200:
            resp.close()
            raise OfacDownloadError(f"HTTP {resp.status_code} from {redact_url(current)}")
        declared = resp.headers.get("Content-Length")
        if declared and int(declared) > max_bytes:
            resp.close()
            raise OfacDownloadError(f"declared size {declared} exceeds cap {max_bytes}")
        h, chunks, total = hashlib.sha256(), [], 0
        for chunk in resp.iter_content(chunk_size=1 << 16):
            total += len(chunk)
            if total > max_bytes:
                resp.close()
                raise OfacDownloadError(f"download exceeded cap of {max_bytes} bytes; aborted")
            h.update(chunk)
            chunks.append(chunk)
        resp.close()
        keep = ("Content-Type", "Last-Modified", "ETag", "Content-Disposition", "Date")
        return OfacDownload(url, redact_url(current), resp.status_code, h.hexdigest(), total,
                            {k: resp.headers[k] for k in keep if k in resp.headers}, hops, b"".join(chunks))
    raise OfacDownloadError("too many redirects")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


@dataclass(frozen=True)
class SanctionedAddress:
    address: str
    sdn_uid: str
    sdn_name: str
    sdn_type: str
    programs: tuple[str, ...]
    id_uid: str

    def to_dict(self) -> dict[str, Any]:
        d = dict(self.__dict__)
        d["programs"] = list(self.programs)
        return d


def parse_sdn_xml(content: bytes) -> tuple[dict[str, Any], list[SanctionedAddress], list[dict[str, str]]]:
    """Return (publish_info, valid XBT addresses, rejected XBT entries) from classic SDN.XML bytes.

    Addresses are kept exactly as published (no case folding). Entries that do not validate as Bitcoin mainnet
    addresses are returned separately, never silently dropped.
    """
    root = ET.fromstring(content)  # expat: no external entity resolution
    info: dict[str, Any] = {"root": _local(root.tag), "namespace": root.tag[1:].split("}")[0] if "}" in root.tag else ""}
    good: list[SanctionedAddress] = []
    bad: list[dict[str, str]] = []
    n_entries = 0
    for child in root:
        name = _local(child.tag)
        if name == "publshInformation":  # (sic) element name in the OFAC schema
            for f in child:
                info[_local(f.tag)] = (f.text or "").strip()
        elif name == "sdnEntry":
            n_entries += 1
            vals = {_local(f.tag): (f.text or "").strip() for f in child if len(f) == 0}
            uid = vals.get("uid", "")
            sdn_name = " ".join(x for x in (vals.get("firstName", ""), vals.get("lastName", "")) if x)
            programs = tuple((p.text or "").strip() for f in child if _local(f.tag) == "programList" for p in f)
            for f in child:
                if _local(f.tag) != "idList":
                    continue
                for id_el in f:
                    idv = {_local(x.tag): (x.text or "").strip() for x in id_el}
                    if idv.get("idType") != XBT_ID_TYPE:
                        continue
                    addr = idv.get("idNumber", "")
                    try:
                        validate_address(addr)
                    except ValueError as exc:
                        bad.append({"sdn_uid": uid, "idNumber": addr, "reason": str(exc)})
                        continue
                    good.append(SanctionedAddress(addr, uid, sdn_name, vals.get("sdnType", ""), programs,
                                                  idv.get("uid", "")))
    info["sdn_entries_parsed"] = n_entries
    return info, good, bad


@dataclass
class SanctionsList:
    """In-memory screening index. Exact, case-sensitive address matching only."""

    entries: dict[str, list[SanctionedAddress]]
    source: dict[str, Any]

    @classmethod
    def from_records(cls, records: list[dict], source: dict) -> "SanctionsList":
        idx: dict[str, list[SanctionedAddress]] = {}
        for r in records:
            sa = SanctionedAddress(r["address"], r["sdn_uid"], r["sdn_name"], r["sdn_type"],
                                   tuple(r["programs"]), r["id_uid"])
            idx.setdefault(sa.address, []).append(sa)
        return cls(idx, source)

    def __len__(self) -> int:
        return len(self.entries)

    def lookup(self, address: str | None) -> list[SanctionedAddress]:
        return self.entries.get(address, []) if address else []

    def screen(self, addresses: list[tuple[str | None, dict]]) -> list[dict]:
        """``addresses``: (address, context) pairs. Returns one hit per (address, context, SDN entry)."""
        hits = []
        for addr, ctx in addresses:
            for sa in self.lookup(addr):
                hits.append({"address": addr, **ctx, "sdn_uid": sa.sdn_uid, "sdn_name": sa.sdn_name,
                             "sdn_type": sa.sdn_type, "programs": list(sa.programs)})
        return hits


def load_sanctions_list(path, verify_sha256: bool = True) -> SanctionsList:
    """Load the tracked extract written by experiment E007 (see experiments/e007_ofac_sanctions.py)."""
    import json
    from pathlib import Path

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if verify_sha256:
        body = json.dumps(data["addresses"], sort_keys=True, separators=(",", ":")).encode()
        if hashlib.sha256(body).hexdigest() != data["addresses_sha256"]:
            raise ValueError("sanctions extract checksum mismatch")
    return SanctionsList.from_records(data["addresses"], data["source"])


SCREENING_CAVEAT = ("A sanctions screening hit means an address exactly matches an address published on the OFAC SDN "
                    "list. It is a hit for analyst review, not a determination of wrongdoing by any party to the "
                    "transaction. Screening depends on the list version recorded here.")

__all__ = ["OFAC_SDN_XML_URL", "ALLOWED_OFAC_HOSTS", "XBT_ID_TYPE", "OfacDownload", "OfacDownloadError",
           "download_sdn_xml", "parse_sdn_xml", "SanctionedAddress", "SanctionsList", "load_sanctions_list",
           "SCREENING_CAVEAT"]
