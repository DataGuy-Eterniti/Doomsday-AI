"""Evidence graph for a case: block -> transactions -> addresses -> sanctioned entity.

Built only from the case's *checked* claim references, so every node and edge on screen is something the verifier
re-fetched. Nothing is inferred: an edge exists only where a claim cited it (for example ``outputs[1].address`` on a
transaction). Each node and edge carries the verification outcome of the references behind it, and the ids of the
claims that cite it, so the UI can link graph and claims both ways.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

IO_FIELD = re.compile(r"^(inputs|outputs)\[(\d+)\]\.(address|value_sats)$")
COLUMNS = ("block", "tx", "address", "entity")
COLUMN_TITLES = {"block": "Block", "tx": "Transactions", "address": "Addresses", "entity": "Sanctioned entity"}
RANK = {"VERIFIED": 0, "UNVERIFIABLE": 1, "UNSUPPORTED": 2, "CONTRADICTED": 3}

# Layout (SVG user units; the SVG scales to its container).
WIDTH, NODE_W, NODE_H, ROW, TOP = 1100, 196, 46, 66, 44
COL_X = {"block": 10, "tx": 250, "address": 624, "entity": 894}


def _worst(a: str, b: str) -> str:
    return a if RANK.get(a, 1) >= RANK.get(b, 1) else b


def short(i: str, head: int = 8, tail: int = 4) -> str:
    return i if len(i) <= head + tail + 1 else f"{i[:head]}…{i[-tail:]}"


def btc(sats) -> str:
    try:
        return f"{int(sats) / 1e8:,.8f} BTC"
    except (TypeError, ValueError):
        return str(sats)


@dataclass
class Node:
    key: str
    kind: str
    label: str
    sub: str = ""
    full: str = ""
    status: str = "VERIFIED"
    claims: set = field(default_factory=set)
    facts: dict = field(default_factory=dict)
    x: float = 0
    y: float = 0

    def touch(self, outcome: str, claim: str, fact: tuple | None = None):
        self.status = _worst(self.status, outcome)
        self.claims.add(claim)
        if fact:
            self.facts.setdefault(fact[0], fact[1])


@dataclass
class Edge:
    src: str
    dst: str
    kind: str            # contains | input | output | listed
    label: str = ""
    status: str = "VERIFIED"
    claims: set = field(default_factory=set)
    path: str = ""
    lx: float = 0
    ly: float = 0


def _value(ref: dict):
    """The source value when the verifier fetched one, otherwise what the claim asserted."""
    return ref.get("actual") if ref.get("actual") is not None else ref.get("claimed")


def build_graph(results: list[dict]) -> dict | None:
    nodes: dict[str, Node] = {}
    edges: dict[tuple, Edge] = {}

    def node(key, kind, label, full="", sub=""):
        if key not in nodes:
            nodes[key] = Node(key, kind, label, sub=sub, full=full)
        return nodes[key]

    def edge(src, dst, kind, outcome, claim, label=""):
        e = edges.setdefault((src, dst, kind, label), Edge(src, dst, kind, label=label))
        e.status = _worst(e.status, outcome)
        e.claims.add(claim)

    io: dict[tuple, dict] = {}     # (txid, side, index) -> {"address": .., "value": .., outcome, claims}
    tx_heights: dict[str, tuple] = {}
    block_height = None
    for r in results:
        cid = r.get("claim_id", "")
        for ref in r.get("refs", []):
            t, i, f = ref.get("type"), str(ref.get("id", "")), str(ref.get("field", ""))
            out = ref.get("outcome", "UNVERIFIABLE")
            v = _value(ref)
            if t == "block":
                n = node(f"block:{i}", "block", f"Block {short(i, 6, 6)}", i)
                n.touch(out, cid, (f, v))
                if f == "height":
                    block_height = v
                    n.label = f"Block {v}"
            elif t == "tx":
                n = node(f"tx:{i}", "tx", short(i), i)
                m = IO_FIELD.match(f)
                if m:
                    slot = io.setdefault((i, m.group(1), int(m.group(2))), {"outcome": "VERIFIED", "claims": set()})
                    slot["address" if m.group(3) == "address" else "value"] = v
                    slot["outcome"] = _worst(slot["outcome"], out)
                    slot["claims"].add(cid)
                    n.touch(out, cid)
                else:
                    n.touch(out, cid, (f, v))
                    if f == "block_height":
                        tx_heights[i] = (v, out, cid)
            elif t == "sanctions":
                a = node(f"addr:{i}", "address", short(i, 7, 5), i)
                a.touch(out, cid, ("sanctions." + f, v))
                if f == "listed" and v is True:
                    a.sub = "OFAC SDN exact match"
            elif t == "address":
                node(f"addr:{i}", "address", short(i, 7, 5), i).touch(out, cid, (f, v))

    for (txid, side, idx), slot in io.items():
        addr = slot.get("address")
        if not isinstance(addr, str) or not addr:
            continue
        a = node(f"addr:{addr}", "address", short(addr, 7, 5), addr)
        label = f"{'in' if side == 'inputs' else 'out'}[{idx}]" + (f" · {btc(slot['value'])}" if "value" in slot else "")
        for cid in slot["claims"]:
            a.touch(slot["outcome"], cid)
            if side == "inputs":
                edge(a.key, f"tx:{txid}", "input", slot["outcome"], cid, label)
            else:
                edge(f"tx:{txid}", a.key, "output", slot["outcome"], cid, label)

    blocks = [n for n in nodes.values() if n.kind == "block"]
    for txid, (h, out, cid) in tx_heights.items():
        for b in blocks:
            if block_height is not None and h == block_height:
                edge(b.key, f"tx:{txid}", "contains", out, cid, f"height {h}")

    for n in list(nodes.values()):
        if n.kind != "address" or "sanctions.sdn_name" not in n.facts:
            continue
        name, uid = n.facts["sanctions.sdn_name"], n.facts.get("sanctions.sdn_uid")
        e = node(f"sdn:{uid or name}", "entity", str(name), str(name), f"SDN uid {uid}" if uid else "OFAC SDN entry")
        for r in results:
            for ref in r.get("refs", []):
                if ref.get("type") == "sanctions" and str(ref.get("id")) == n.full and ref.get("field") == "sdn_name":
                    e.touch(ref.get("outcome", "UNVERIFIABLE"), r.get("claim_id", ""))
                    edge(n.key, e.key, "listed", ref.get("outcome", "UNVERIFIABLE"), r.get("claim_id", ""), "listed")

    if not any(n.kind in ("tx", "address") for n in nodes.values()):
        return None   # nothing to draw beyond a lone block or signal

    for n in nodes.values():   # short facts shown under the label
        f = n.facts
        if n.kind == "tx" and "n_inputs" in f:
            n.sub = f"{f['n_inputs']} in · {f.get('n_outputs', '?')} out"
        elif n.kind == "block" and "tx_count" in f:
            n.sub = f"{f['tx_count']} transactions"

    _layout(nodes, edges)
    cols = {c: [n for n in nodes.values() if n.kind == c] for c in COLUMNS}
    height = max(TOP + max((len(v) for v in cols.values()), default=1) * ROW + 10, 180)
    return {
        "width": WIDTH, "height": height, "node_w": NODE_W, "node_h": NODE_H,
        "columns": [{"title": COLUMN_TITLES[c], "x": COL_X[c] + NODE_W / 2} for c in COLUMNS if cols[c]],
        "nodes": [_node_view(n) for n in nodes.values()],
        "edges": [_edge_view(e) for e in edges.values()],
        "counts": {
            "transactions": len(cols["tx"]), "addresses": len(cols["address"]), "entities": len(cols["entity"]),
            "sdn_matches": sum(1 for e in edges.values() if e.kind == "listed" and e.status == "VERIFIED"),
            "unverified": sum(1 for x in list(nodes.values()) + list(edges.values()) if x.status != "VERIFIED"),
        },
    }


def _layout(nodes: dict[str, Node], edges: dict[tuple, Edge]) -> None:
    neighbours: dict[str, list[str]] = {}
    for e in edges.values():
        neighbours.setdefault(e.src, []).append(e.dst)
        neighbours.setdefault(e.dst, []).append(e.src)
    order: dict[str, float] = {}
    for c in COLUMNS:   # barycentre ordering against the column already placed reduces crossings
        col = [n for n in nodes.values() if n.kind == c]
        first_seen = {n.key: i for i, n in enumerate(col)}
        def key(n):
            placed = [order[k] for k in neighbours.get(n.key, []) if k in order]
            return (sum(placed) / len(placed) if placed else 1e6, first_seen[n.key])
        col.sort(key=key)
        count = max(len([n for n in nodes.values() if n.kind == k]) for k in COLUMNS)
        offset = (count - len(col)) * ROW / 2
        for idx, n in enumerate(col):
            n.x, n.y = COL_X[c], TOP + offset + idx * ROW
            order[n.key] = idx + offset / ROW
    for e in edges.values():
        a, b = nodes[e.src], nodes[e.dst]
        left, right = (a, b) if a.x <= b.x else (b, a)
        x1, y1 = left.x + NODE_W, left.y + NODE_H / 2
        x2, y2 = right.x, right.y + NODE_H / 2
        mx = (x1 + x2) / 2
        if a is left:
            e.path = f"M{x1:.1f},{y1:.1f} C{mx:.1f},{y1:.1f} {mx:.1f},{y2:.1f} {x2 - 4:.1f},{y2:.1f}"
        else:   # funds flow right-to-left (an address spending into a transaction): draw it in that direction
            e.path = f"M{x2:.1f},{y2:.1f} C{mx:.1f},{y2:.1f} {mx:.1f},{y1:.1f} {x1 + 4:.1f},{y1:.1f}"
        e.lx, e.ly = mx, (y1 + y2) / 2 - 5


def _node_view(n: Node) -> dict:
    return {"key": n.key, "kind": n.kind, "label": n.label, "sub": n.sub, "full": n.full, "status": n.status,
            "x": round(n.x, 1), "y": round(n.y, 1), "claims": " ".join(sorted(n.claims, key=_claim_order)),
            "first_claim": min(n.claims, key=_claim_order) if n.claims else "",
            "facts": [(k, "" if v is None else str(v)) for k, v in n.facts.items()]}


def _edge_view(e: Edge) -> dict:
    return {"src": e.src, "dst": e.dst, "kind": e.kind, "label": e.label, "status": e.status, "path": e.path,
            "lx": round(e.lx, 1), "ly": round(e.ly, 1), "claims": " ".join(sorted(e.claims, key=_claim_order))}


def _claim_order(c: str):
    digits = "".join(ch for ch in c if ch.isdigit())
    return (int(digits) if digits else 0, c)


def trace_steps(memory: dict, verification: dict, status: str) -> list[dict]:
    """The investigation as a sequence: each tool call, then verification, then the human decision."""
    steps = [{"kind": "signal", "title": "Signal", "detail": str(memory.get("signal_id", "")).split(":")[-1].replace("_", " "),
              "ok": True}]
    for s in memory.get("steps") or []:
        args = s.get("args") or {}
        scalars = [v for v in args.values() if isinstance(v, (str, int, float))] if isinstance(args, dict) else [args]
        target = str(scalars[0]) if scalars else ""
        target = short(target, 6, 4) if len(target) > 16 else target
        steps.append({"kind": "tool", "title": str(s.get("tool", "")).replace("_", " "), "detail": target,
                      "ok": bool(s.get("ok")), "evidence": s.get("evidence_id") or "", "thought": s.get("thought") or ""})
    steps.append({"kind": "verify", "title": "Verifier",
                  "detail": f"{verification.get('claims_verified', 0)}/{verification.get('claims_total', 0)} claims",
                  "ok": bool(verification.get("passed"))})
    steps.append({"kind": "human", "title": "Analyst", "detail": status, "ok": status != "pending", "pending": status == "pending"})
    return steps
