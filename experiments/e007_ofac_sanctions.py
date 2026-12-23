"""E007 - Acquire the official OFAC SDN list and extract its Bitcoin (XBT) addresses with provenance.

Run: .venv\\Scripts\\python.exe -m experiments.e007_ofac_sanctions [--max-mb 50]

Writes
  data/raw/ofac/<run>/SDN.XML                                        (git-ignored; exact bytes as served)
  results/processed/e007_ofac_sanctions/<run>/xbt_addresses.json     (tracked extract with embedded checksum)
  data/provenance/<run>.json, data/manifests/<run>.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from src.connectors.ofac import OFAC_SDN_XML_URL, SCREENING_CAVEAT, XBT_ID_TYPE, download_sdn_xml, parse_sdn_xml
from src.provenance import REPO_ROOT, build_manifest, make_run_id, utc_now_iso, write_json

MANIFESTS = REPO_ROOT / "data" / "manifests"


def extract_path(run_id: str) -> Path:
    return REPO_ROOT / "results" / "processed" / "e007_ofac_sanctions" / run_id / "xbt_addresses.json"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-mb", type=float, default=50.0)
    a = ap.parse_args()
    run_id, started = make_run_id("E007"), utc_now_iso()
    dl = download_sdn_xml(OFAC_SDN_XML_URL, max_bytes=int(a.max_mb * 1024 * 1024))
    retrieved = utc_now_iso()
    raw_path = REPO_ROOT / "data" / "raw" / "ofac" / run_id / "SDN.XML"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_bytes(dl.content)
    info, good, bad = parse_sdn_xml(dl.content)
    records = sorted((s.to_dict() for s in good), key=lambda r: (r["address"], r["sdn_uid"]))
    body = json.dumps(records, sort_keys=True, separators=(",", ":")).encode()
    source = {"publisher": "U.S. Department of the Treasury, Office of Foreign Assets Control (OFAC)",
              "list": "Specially Designated Nationals and Blocked Persons List (SDN), classic XML",
              "url": OFAC_SDN_XML_URL, "final_url": dl.final_url, "retrieved_at_utc": retrieved,
              "raw_sha256": dl.sha256, "raw_bytes": dl.size_bytes, "http_headers": dl.headers,
              "publish_info": info, "id_type": XBT_ID_TYPE, "run_id": run_id}
    extract = {"source": source, "caveat": SCREENING_CAVEAT,
               "counts": {"xbt_ids_valid": len(records), "distinct_addresses": len({r["address"] for r in records}),
                          "distinct_sdn_entries": len({r["sdn_uid"] for r in records}),
                          "xbt_ids_rejected": len(bad)},
               "rejected": bad, "addresses_sha256": hashlib.sha256(body).hexdigest(), "addresses": records}
    ep = write_json(extract_path(run_id), extract)
    prov = write_json(REPO_ROOT / "data" / "provenance" / f"{run_id}.json",
                      {"run_id": run_id, "dataset": "OFAC SDN list (XBT addresses)", **source,
                       "licence": "U.S. Government work; public domain in the U.S. (17 U.S.C. 105)",
                       "personal_data": "Names of designated persons and entities as published by OFAC; "
                                        "used only for exact-match screening"})
    man = build_manifest(run_id=run_id, experiment="E007_ofac_sanctions", started_at=started,
                         config={"url": OFAC_SDN_XML_URL, "max_bytes": int(a.max_mb * 1024 * 1024)},
                         files=[raw_path, ep, prov], extra={"summary": extract["counts"] | {
                             "publish_info": info, "raw_sha256": dl.sha256, "raw_bytes": dl.size_bytes}})
    mp = write_json(MANIFESTS / f"{run_id}.json", man)
    print(json.dumps({"publish_info": info, "raw_bytes": dl.size_bytes, "raw_sha256": dl.sha256,
                      "hops": dl.hops, **extract["counts"]}, indent=1))
    print("manifest:", mp.relative_to(REPO_ROOT).as_posix())


if __name__ == "__main__":
    main()
