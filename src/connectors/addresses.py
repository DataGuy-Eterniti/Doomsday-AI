"""Derive mainnet addresses from standard output scripts (pure Python, no dependencies).

Encodings: Base58Check (P2PKH version 0x00, P2SH 0x05), BIP-173 bech32 (witness v0) and BIP-350 bech32m (v1+).
Scripts without a standard address (P2PK, OP_RETURN, bare multisig, P2A, nonstandard) return ``None``. Esplora
behaves the same way, except that it gives an address for P2A anchors, which we do not use for screening.
Cross-checked against Esplora ``scriptpubkey_address`` values in tests.
"""

from __future__ import annotations

import hashlib

_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_BECH32 = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
_BECH32_CONST, _BECH32M_CONST = 1, 0x2BC830A3


def base58check(version: int, payload: bytes) -> str:
    data = bytes([version]) + payload
    data += hashlib.sha256(hashlib.sha256(data).digest()).digest()[:4]
    n = int.from_bytes(data, "big")
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = _B58[r] + out
    return "1" * (len(data) - len(data.lstrip(b"\x00"))) + out


def _polymod(values: list[int]) -> int:
    gen = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)
    chk = 1
    for v in values:
        b = chk >> 25
        chk = (chk & 0x1FFFFFF) << 5 ^ v
        for i in range(5):
            chk ^= gen[i] if (b >> i) & 1 else 0
    return chk


def _convertbits(data: bytes, frombits: int, tobits: int) -> list[int]:
    acc, bits, out, maxv = 0, 0, [], (1 << tobits) - 1
    for b in data:
        acc = (acc << frombits) | b
        bits += frombits
        while bits >= tobits:
            bits -= tobits
            out.append((acc >> bits) & maxv)
    if bits:
        out.append((acc << (tobits - bits)) & maxv)
    return out


def segwit_address(witver: int, program: bytes, hrp: str = "bc") -> str:
    data = [witver] + _convertbits(program, 8, 5)
    const = _BECH32_CONST if witver == 0 else _BECH32M_CONST
    hrp_exp = [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]
    pm = _polymod(hrp_exp + data + [0] * 6) ^ const
    checksum = [(pm >> 5 * (5 - i)) & 31 for i in range(6)]
    return hrp + "1" + "".join(_BECH32[d] for d in data + checksum)


def script_to_address(script: bytes) -> str | None:
    n = len(script)
    if n == 25 and script[:3] == b"\x76\xa9\x14" and script[23:] == b"\x88\xac":
        return base58check(0x00, script[3:23])
    if n == 23 and script[:2] == b"\xa9\x14" and script[22] == 0x87:
        return base58check(0x05, script[2:22])
    if n in (22, 34) and script[0] == 0x00 and script[1] == n - 2:
        return segwit_address(0, script[2:])
    if n == 34 and script[0] == 0x51 and script[1] == 0x20:
        return segwit_address(1, script[2:])
    return None
