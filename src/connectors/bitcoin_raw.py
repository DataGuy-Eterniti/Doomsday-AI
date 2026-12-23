"""Bitcoin consensus-format block/transaction parser with integrity verification.

Parsing raw blocks locally (instead of trusting a third-party JSON view) lets us
verify every retrieved block cryptographically:

1. ``double_sha256(header)`` reversed must equal the requested block hash;
2. the Merkle root recomputed from the parsed txids must equal the header's;
3. the header hash must satisfy the proof-of-work target encoded in ``bits``.

If all three hold, the transaction list and every output value are exactly what
the Bitcoin network committed to: the API could not have altered them.

Reference: Bitcoin developer documentation, "Block chain" and "Transactions"
(https://developer.bitcoin.org/reference/block_chain.html), BIP-141 (SegWit
serialization), BIP-144 (witness serialization).
"""

from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass, field
from typing import Any

from src.connectors.addresses import script_to_address

SATS_PER_BTC = 100_000_000


class BlockParseError(ValueError):
    pass


def double_sha256(data: bytes) -> bytes:
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()


def hash_to_hex(h: bytes) -> str:
    """Internal byte order -> conventional (reversed) display hex."""
    return h[::-1].hex()


class _Reader:
    __slots__ = ("data", "pos")

    def __init__(self, data: bytes, pos: int = 0) -> None:
        self.data = data
        self.pos = pos

    def read(self, n: int) -> bytes:
        if n < 0 or self.pos + n > len(self.data):
            raise BlockParseError(f"unexpected end of data at offset {self.pos} (+{n})")
        out = self.data[self.pos : self.pos + n]
        self.pos += n
        return out

    def u8(self) -> int:
        return self.read(1)[0]

    def u32(self) -> int:
        return struct.unpack("<I", self.read(4))[0]

    def i32(self) -> int:
        return struct.unpack("<i", self.read(4))[0]

    def u64(self) -> int:
        return struct.unpack("<Q", self.read(8))[0]

    def varint(self) -> int:
        b = self.u8()
        if b < 0xFD:
            return b
        if b == 0xFD:
            return struct.unpack("<H", self.read(2))[0]
        if b == 0xFE:
            return self.u32()
        return self.u64()

    def peek(self, n: int) -> bytes:
        return self.data[self.pos : self.pos + n]


def classify_script(script: bytes) -> str:
    """Standard output script templates (Bitcoin Core ``solver`` naming)."""
    n = len(script)
    if n == 25 and script[:3] == b"\x76\xa9\x14" and script[23:] == b"\x88\xac":
        return "p2pkh"
    if n == 23 and script[:2] == b"\xa9\x14" and script[22] == 0x87:
        return "p2sh"
    if n == 22 and script[:2] == b"\x00\x14":
        return "p2wpkh"
    if n == 34 and script[:2] == b"\x00\x20":
        return "p2wsh"
    if n == 34 and script[:2] == b"\x51\x20":
        return "p2tr"
    if n >= 1 and script[0] == 0x6A:
        return "op_return"
    if (n == 35 and script[0] == 0x21 and script[-1] == 0xAC) or (
        n == 67 and script[0] == 0x41 and script[-1] == 0xAC
    ):
        return "p2pk"
    if n == 4 and script == b"\x51\x02\x4e\x73":
        return "p2a"  # pay-to-anchor (Bitcoin Core 28+)
    if n >= 4 and script[-1] == 0xAE:
        return "multisig_or_bare"
    return "nonstandard"


@dataclass(frozen=True)
class TxOutput:
    value_sats: int
    script_type: str
    script_len: int
    address: str | None = None  # derived from standard scripts (src.connectors.addresses); None otherwise


@dataclass
class ParsedTx:
    txid: str
    version: int
    is_segwit: bool
    is_coinbase: bool
    n_inputs: int
    outputs: list[TxOutput]
    locktime: int
    size: int
    weight: int

    @property
    def total_output_sats(self) -> int:
        return sum(o.value_sats for o in self.outputs)


@dataclass
class ParsedBlock:
    block_hash: str
    version: int
    prev_block_hash: str
    merkle_root: str
    timestamp: int
    bits: int
    nonce: int
    txs: list[ParsedTx] = field(default_factory=list)
    size: int = 0

    @property
    def target(self) -> int:
        return bits_to_target(self.bits)

    def summary(self) -> dict[str, Any]:
        return {
            "block_hash": self.block_hash,
            "version": self.version,
            "prev_block_hash": self.prev_block_hash,
            "merkle_root": self.merkle_root,
            "timestamp": self.timestamp,
            "bits": f"{self.bits:08x}",
            "nonce": self.nonce,
            "tx_count": len(self.txs),
            "size_bytes": self.size,
        }


def bits_to_target(bits: int) -> int:
    exponent = bits >> 24
    mantissa = bits & 0x007FFFFF
    if exponent <= 3:
        return mantissa >> (8 * (3 - exponent))
    return mantissa << (8 * (exponent - 3))


def merkle_root(txids_internal: list[bytes]) -> bytes:
    """Bitcoin Merkle root (duplicate-last on odd levels) over internal-order hashes."""
    if not txids_internal:
        raise BlockParseError("cannot compute Merkle root of an empty transaction list")
    level = list(txids_internal)
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        level = [double_sha256(level[i] + level[i + 1]) for i in range(0, len(level), 2)]
    return level[0]


def _parse_tx(r: _Reader) -> tuple[ParsedTx, bytes]:
    start = r.pos
    version = r.i32()
    is_segwit = r.peek(2) == b"\x00\x01"
    if is_segwit:
        r.read(2)
    io_start = r.pos

    n_in = r.varint()
    is_coinbase = False
    for i in range(n_in):
        prev_txid = r.read(32)
        prev_vout = r.u32()
        if i == 0 and n_in == 1 and prev_txid == b"\x00" * 32 and prev_vout == 0xFFFFFFFF:
            is_coinbase = True
        r.read(r.varint())  # scriptSig
        r.u32()  # sequence

    n_out = r.varint()
    outputs: list[TxOutput] = []
    for _ in range(n_out):
        value = r.u64()
        script = r.read(r.varint())
        outputs.append(TxOutput(value, classify_script(script), len(script), script_to_address(script)))
    io_end = r.pos

    if is_segwit:
        for _ in range(n_in):
            for _ in range(r.varint()):
                r.read(r.varint())
    locktime_bytes = r.read(4)
    end = r.pos

    base = r.data[start : start + 4] + r.data[io_start:io_end] + locktime_bytes
    txid_internal = double_sha256(base)
    total_size = end - start
    weight = len(base) * 3 + total_size  # BIP-141: base*3 + total
    tx = ParsedTx(
        txid=hash_to_hex(txid_internal),
        version=version,
        is_segwit=is_segwit,
        is_coinbase=is_coinbase,
        n_inputs=n_in,
        outputs=outputs,
        locktime=struct.unpack("<I", locktime_bytes)[0],
        size=total_size,
        weight=weight,
    )
    return tx, txid_internal


def parse_tx(raw: bytes) -> ParsedTx:
    r = _Reader(raw)
    tx, _ = _parse_tx(r)
    if r.pos != len(raw):
        raise BlockParseError(f"{len(raw) - r.pos} trailing bytes after transaction")
    return tx


@dataclass
class BlockVerification:
    hash_matches: bool
    merkle_root_matches: bool
    proof_of_work_valid: bool
    fully_consumed: bool

    @property
    def ok(self) -> bool:
        return all(self.__dict__.values())

    def to_dict(self) -> dict[str, Any]:
        return {**self.__dict__, "ok": self.ok}


def parse_block(raw: bytes) -> tuple[ParsedBlock, list[bytes]]:
    """Parse a serialized block. Returns the block and internal-order txids."""
    if len(raw) < 81:
        raise BlockParseError("data too short to be a block")
    r = _Reader(raw)
    header = r.read(80)
    h = _Reader(header)
    version = h.i32()
    prev = h.read(32)
    mroot = h.read(32)
    timestamp = h.u32()
    bits = h.u32()
    nonce = h.u32()

    n_tx = r.varint()
    txs: list[ParsedTx] = []
    txids_internal: list[bytes] = []
    for _ in range(n_tx):
        tx, tid = _parse_tx(r)
        txs.append(tx)
        txids_internal.append(tid)
    block = ParsedBlock(
        block_hash=hash_to_hex(double_sha256(header)),
        version=version,
        prev_block_hash=hash_to_hex(prev),
        merkle_root=hash_to_hex(mroot),
        timestamp=timestamp,
        bits=bits,
        nonce=nonce,
        txs=txs,
        size=len(raw),
    )
    block._consumed = r.pos == len(raw)  # type: ignore[attr-defined]
    return block, txids_internal


def parse_and_verify_block(raw: bytes, expected_hash: str) -> tuple[ParsedBlock, BlockVerification]:
    block, txids_internal = parse_block(raw)
    header_hash_int = int.from_bytes(double_sha256(raw[:80]), "little")
    verification = BlockVerification(
        hash_matches=block.block_hash == expected_hash.lower(),
        merkle_root_matches=hash_to_hex(merkle_root(txids_internal)) == block.merkle_root,
        proof_of_work_valid=header_hash_int <= block.target,
        fully_consumed=getattr(block, "_consumed", False),
    )
    return block, verification
