"""The evidence gate. The model may only submit typed findings; plain code checks each one and writes its sentence.

The model never writes a number, an address or a sentence that reaches the case note.
"""
from __future__ import annotations

from datetime import datetime, timezone

from src.withdrawal.graph import Graph, _in, _out
from src.withdrawal.sources import SourceError

FINDING_TYPES = ("listed", "not_listed", "path", "activity")


def btc(sats: int) -> str:
    return f"{sats / 1e8:.8f}".rstrip("0").rstrip(".") + " BTC"


def short(address: str) -> str:
    return f"{address[:8]}…{address[-6:]}"


def count(n: int, one: str, many: str) -> str:
    return f"{n:,} {one if n == 1 else many}"


def _day(epoch: int | None) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%d %b %Y") if epoch else "date unknown"


def _blocked(finding, reason: str) -> dict:
    return {"ok": False, "finding": finding, "reason": reason}


def check_finding(f, graph: Graph, source, tx_cache: dict | None = None) -> dict:
    """Return {ok, finding, text, cites} or {ok: False, finding, reason}."""
    if not isinstance(f, dict) or f.get("type") not in FINDING_TYPES:
        return _blocked(f, "Not a kind of finding that can be checked against evidence.")
    kind = f["type"]
    if kind == "path":
        return _check_path(f, graph, source, {} if tx_cache is None else tx_cache)
    n = graph.node(str(f.get("node")))
    if n is None:
        return _blocked(f, f"{f.get('node')!r} is not an address seen in this check.")
    who = "The destination" if n["id"] == "N0" else f"Address {short(n['address'])}"
    cite = [{"kind": "address", "id": n["address"]}]
    if kind == "listed":
        if not n["listed"]:
            return _blocked(f, f"{who} does not match any address on the loaded sanctions list.")
        return {"ok": True, "finding": f, "cites": cite,
                "text": f"{who} exactly matches an address on the sanctions list, under {', '.join(n['listing'])}."}
    if kind == "not_listed":
        if n["listed"]:
            return _blocked(f, f"{who} is on the loaded sanctions list, so this is false.")
        return {"ok": True, "finding": f, "cites": cite,
                "text": f"{who} does not match any address on the sanctions list. This is not a clearance."}
    if not n["opened"]:
        return _blocked(f, f"{who} was never opened, so its activity is unknown.")
    for key in ("tx_count", "balance_sats"):
        if key in f and f[key] != n[key]:
            return _blocked(f, f"{key} is {n[key]}, not {f[key]}.")
    return {"ok": True, "finding": f, "cites": cite,
            "text": f"{who} has {count(n['tx_count'] or 0, 'confirmed transaction', 'confirmed transactions')} and a balance of "
                    f"{btc(n['balance_sats'])}. This check read the newest {n['txs_seen']:,}."}


def _check_path(f: dict, graph: Graph, source, tx_cache: dict) -> dict:
    ids = f.get("nodes")
    if not isinstance(ids, list) or len(ids) < 2 or any(graph.node(str(i)) is None for i in ids):
        return _blocked(f, "The path names an address that was not seen in this check.")
    if len(set(ids)) != len(ids):
        return _blocked(f, "The path visits the same address twice.")
    hops, cites = [], []
    for a, b in zip(ids, ids[1:]):
        k = graph.link(a, b)
        if k is None:
            return _blocked(f, f"No observed transaction links {a} and {b}.")
        src, dst = graph.node(k["src"]), graph.node(k["dst"])
        try:  # fetched again from the source, not trusted from memory
            t = tx_cache.get(k["txid"]) or source.tx(k["txid"])
        except SourceError as exc:
            return _blocked(f, f"The linking transaction could not be fetched again: {exc}")
        tx_cache[k["txid"]] = t
        if src["address"] not in dict(_in(t)) or dst["address"] not in dict(_out(t)):
            return _blocked(f, f"Transaction {k['txid'][:12]}… does not link these addresses.")
        hops.append(f"{short(src['address'])} funded a transaction on {_day(k['block_time'])} with an output of "
                    f"{btc(k['value_sats'])} to {short(dst['address'])}")
        cites.append({"kind": "tx", "id": k["txid"]})
    end = graph.node(ids[-1])
    tail = f" {short(end['address'])} is on the sanctions list, under {', '.join(end['listing'])}." if end["listed"] else ""
    return {"ok": True, "finding": f, "cites": cites, "text": "; ".join(hops) + "." + tail}
