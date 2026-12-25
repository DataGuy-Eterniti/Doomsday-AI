"""Checksum validation for a pasted address. A mistyped address must stop here, not be screened as 'not listed'."""
from __future__ import annotations

import hashlib

from src.connectors.addresses import _B58, _BECH32, _BECH32_CONST, _BECH32M_CONST, _polymod
from src.connectors.bitcoin import validate_address


def check_address(value: str) -> str:
    """Return the address if its format and checksum are valid, else raise ValueError with a plain reason."""
    addr = validate_address((value or "").strip())
    ok = _bech32_ok(addr) if addr.startswith("bc1") else _base58_ok(addr)
    if not ok:
        raise ValueError("the address checksum is wrong, so it is probably mistyped")
    return addr


def _base58_ok(addr: str) -> bool:
    n = 0
    for c in addr:
        n = n * 58 + _B58.index(c)
    if n >= 1 << 200:
        return False
    raw = n.to_bytes(25, "big")
    digest = hashlib.sha256(hashlib.sha256(raw[:21]).digest()).digest()
    return raw[0] in (0x00, 0x05) and digest[:4] == raw[21:]


def _bech32_ok(addr: str) -> bool:
    data = [_BECH32.index(c) for c in addr[3:]]
    if len(data) < 8:
        return False
    const = _polymod([3, 3, 0, 2, 3] + data)  # expanded human-readable part "bc"
    return const == (_BECH32_CONST if data[0] == 0 else _BECH32M_CONST)
