"""What the check has observed so far: addresses (N0, N1, ...) and the transactions that link them.

Two addresses are linked when one funds an input and the other receives an output of the same transaction. That is a
fact about the transaction. It is not proof that one person paid another: outputs include change and batch payouts.
Every address in every fetched transaction is screened here, so a listed address never depends on the model noticing.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from src.connectors.ofac import SanctionsList

MAX_LINKS_PER_OPEN = 14  # links offered to the model per opened address; screening is never capped


def _in(t: dict) -> list[tuple[str, int]]:
    return [(p["scriptpubkey_address"], p.get("value") or 0) for v in t.get("vin", [])
            if (p := v.get("prevout") or {}).get("scriptpubkey_address")]


def _out(t: dict) -> list[tuple[str, int]]:
    return [(o["scriptpubkey_address"], o.get("value") or 0) for o in t.get("vout", []) if o.get("scriptpubkey_address")]


@dataclass
class Graph:
    root: str
    sanctions: SanctionsList
    nodes: list[dict] = field(default_factory=list)
    links: list[dict] = field(default_factory=list)
    screened: set[str] = field(default_factory=set)
    _by_addr: dict[str, dict] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self._add(self.root, 0)

    def _add(self, address: str, depth: int) -> dict:
        if address in self._by_addr:
            return self._by_addr[address]
        hits = self.sanctions.lookup(address)
        self.screened.add(address)
        node = {"id": f"N{len(self.nodes)}", "address": address, "depth": depth, "opened": False, "failed": False,
                "listed": bool(hits), "listing": sorted({h.sdn_name for h in hits}), "tx_count": None,
                "balance_sats": None, "txs_seen": 0}
        self.nodes.append(node)
        self._by_addr[address] = node
        return node

    def node(self, node_id: str) -> dict | None:
        return next((n for n in self.nodes if n["id"] == node_id), None)

    def frontier(self, max_depth: int) -> list[dict]:
        return [n for n in self.nodes if not n["opened"] and not n["failed"] and not n["listed"]
                and n["depth"] < max_depth]

    def ingest(self, node: dict, stats: dict, txs: list[dict]) -> list[dict]:
        """Record an opened address. Returns the nodes seen for the first time."""
        cs = stats.get("chain_stats", {})
        confirmed = [t for t in txs if t.get("status", {}).get("confirmed")]
        node.update(opened=True, tx_count=cs.get("tx_count"), txs_seen=len(confirmed),
                    balance_sats=(cs.get("funded_txo_sum") or 0) - (cs.get("spent_txo_sum") or 0))
        me, found = node["address"], []
        for t in confirmed:
            ins, outs = _in(t), _out(t)
            self.screened.update(a for a, _ in ins + outs)
            if any(a == me for a, _ in ins):
                found += [{"src": me, "dst": a, "value_sats": v, "tx": t} for a, v in outs if a != me]
            got = sum(v for a, v in outs if a == me)
            if got:
                found += [{"src": a, "dst": me, "value_sats": got, "tx": t} for a in dict(ins) if a != me]
            # Listed addresses anywhere in the transaction are kept, even when they are not linked to this one.
        found.sort(key=lambda x: -x["value_sats"])
        before = len(self.nodes)
        keep = self._keep(found, me)
        # Ids follow the address text, so N1 is not the largest. Until 26 Dec 2026 they were sorted by amount, and a model
        # that reads from the top ran out of lookups before it reached small but important links.
        for a in sorted(keep):
            self._add(a, node["depth"] + 1)
        for x in found:
            other = x["dst"] if x["src"] == me else x["src"]
            if other not in self._by_addr:
                continue
            a, b = self._by_addr[x["src"]]["id"], self._by_addr[x["dst"]]["id"]
            same = next((k for k in self.links if k["src"] == a and k["dst"] == b), None)
            if same:
                if x["tx"]["txid"] not in same["_seen"]:
                    same["txs"] += 1
                    same["total_sats"] += x["value_sats"]
                    same["last_block"] = max(same["last_block"] or 0, x["tx"]["status"].get("block_height") or 0)
                same["_seen"].add(x["tx"]["txid"])
            else:
                self.links.append({"src": a, "dst": b, "txid": x["tx"]["txid"], "value_sats": x["value_sats"],
                                   "block_height": x["tx"]["status"].get("block_height"),
                                   "block_time": x["tx"]["status"].get("block_time"), "txs": 1,
                                   "total_sats": x["value_sats"], "last_block": x["tx"]["status"].get("block_height"),
                                   "_seen": {x["tx"]["txid"]}})
        return self.nodes[before:]

    def _keep(self, found: list[dict], me: str) -> set[str]:
        """Addresses to show: every listed one, then in turn by amount, number of transactions and recency."""
        facts: dict[str, list] = {}
        for x in found:
            f = facts.setdefault(x["dst"] if x["src"] == me else x["src"], [0, set(), 0])
            f[0] = max(f[0], x["value_sats"])
            f[1].add(x["tx"]["txid"])
            f[2] = max(f[2], x["tx"]["status"].get("block_height") or 0)
        keep = {a for a in facts if self.sanctions.lookup(a)}
        rest = [a for a in facts if a not in keep and a not in self._by_addr]
        ranks = [sorted(rest, key=lambda a: (-facts[a][0], a)), sorted(rest, key=lambda a: (-len(facts[a][1]), -facts[a][0], a)),
                 sorted(rest, key=lambda a: (-facts[a][2], a))]
        picked: list[str] = []
        for row in zip(*ranks):
            for a in row:
                if a not in picked and len(picked) < MAX_LINKS_PER_OPEN:
                    picked.append(a)
        return keep | set(picked)

    def link(self, a: str, b: str) -> dict | None:
        """The observed link between two nodes, in either direction."""
        return next((k for k in self.links if {k["src"], k["dst"]} == {a, b}), None)

    def path_to_root(self, node_id: str) -> list[str]:
        """Shortest observed chain from N0 to a node."""
        seen, queue = {"N0"}, [["N0"]]
        while queue:
            path = queue.pop(0)
            if path[-1] == node_id:
                return path
            for k in self.links:
                if path[-1] in (k["src"], k["dst"]):
                    nxt = k["dst"] if path[-1] == k["src"] else k["src"]
                    if nxt not in seen:
                        seen.add(nxt)
                        queue.append(path + [nxt])
        return []

    def to_dict(self) -> dict:
        return {"nodes": [dict(n) for n in self.nodes], "links": [{a: b for a, b in k.items() if a != "_seen"} for k in self.links], "addresses_screened": len(self.screened)}
