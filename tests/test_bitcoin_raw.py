"""Tests for the consensus-format block parser using real, checksummed fixtures."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.connectors.bitcoin_raw import (
    BlockParseError,
    bits_to_target,
    classify_script,
    double_sha256,
    merkle_root,
    parse_and_verify_block,
    parse_tx,
)
from src.provenance import sha256_bytes

FIX = Path(__file__).parent / "fixtures"
GENESIS_HASH = "000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f"
GENESIS_COINBASE_TXID = "4a5e1e4baab89f3a32518a88c31bc87f618f76673e2cc77ab2127b7afdeda33b"
BLOCK170_HASH = "00000000d1145790a8694403d4063f323d499e655c83426834d4ce2f8dd4a2ee"
BLOCK170_SPEND_TXID = "f4184fc596403b9d638783cf57adfe4c75c605f6356fbc91338530e9831e9e16"


def _hex(name: str) -> bytes:
    return bytes.fromhex((FIX / name).read_text(encoding="ascii").strip())


def test_fixture_checksums_match_provenance():
    prov = json.loads((FIX / "PROVENANCE.json").read_text(encoding="utf-8"))
    for rec in prov["fixtures"]:
        assert sha256_bytes(_hex(rec["file"])) == rec["sha256_raw_bytes"], rec["file"]


def test_genesis_block_parses_and_verifies():
    block, v = parse_and_verify_block(_hex("block_000000_genesis.hex"), GENESIS_HASH)
    assert v.ok, v.to_dict()
    assert block.timestamp == 1231006505  # 2009-01-03T18:15:05Z
    assert block.prev_block_hash == "0" * 64
    assert len(block.txs) == 1
    cb = block.txs[0]
    assert cb.txid == GENESIS_COINBASE_TXID
    assert cb.is_coinbase and not cb.is_segwit
    assert [(o.value_sats, o.script_type) for o in cb.outputs] == [(5_000_000_000, "p2pk")]


def test_block_170_first_peer_to_peer_payment():
    block, v = parse_and_verify_block(_hex("block_000170_first_p2p_tx.hex"), BLOCK170_HASH)
    assert v.ok
    spend = block.txs[1]
    assert spend.txid == BLOCK170_SPEND_TXID
    assert not spend.is_coinbase
    assert [o.value_sats for o in spend.outputs] == [1_000_000_000, 4_000_000_000]


def test_tampered_block_fails_verification():
    raw = bytearray(_hex("block_000170_first_p2p_tx.hex"))
    # Change one byte inside the first output value of the second tx (amount tampering).
    idx = raw.find((1_000_000_000).to_bytes(8, "little"))
    assert idx > 80
    raw[idx] ^= 0x01
    _, v = parse_and_verify_block(bytes(raw), BLOCK170_HASH)
    assert v.hash_matches  # header untouched...
    assert not v.merkle_root_matches  # ...but the Merkle commitment exposes the change
    assert not v.ok


def test_wrong_expected_hash_detected():
    _, v = parse_and_verify_block(_hex("block_000000_genesis.hex"), BLOCK170_HASH)
    assert not v.hash_matches and not v.ok


def test_trailing_bytes_detected():
    _, v = parse_and_verify_block(_hex("block_000000_genesis.hex") + b"\x00", GENESIS_HASH)
    assert not v.fully_consumed and not v.ok


def test_truncated_block_raises():
    with pytest.raises(BlockParseError):
        parse_and_verify_block(_hex("block_000170_first_p2p_tx.hex")[:200], BLOCK170_HASH)


def test_segwit_tx_txid_weight_and_values_match_api():
    raw = _hex("segwit_tx.hex")
    api = json.loads((FIX / "segwit_tx.json").read_text(encoding="utf-8"))
    tx = parse_tx(raw)
    assert tx.is_segwit
    assert tx.txid == api["txid"]
    assert tx.size == api["size"]
    assert tx.weight == api["weight"]
    assert [o.value_sats for o in tx.outputs] == [o["value"] for o in api["vout"]]
    api_types = {"v0_p2wpkh": "p2wpkh", "v1_p2tr": "p2tr", "p2pkh": "p2pkh", "p2sh": "p2sh",
                 "v0_p2wsh": "p2wsh", "op_return": "op_return"}
    assert [o.script_type for o in tx.outputs] == [
        api_types.get(o["scriptpubkey_type"], o["scriptpubkey_type"]) for o in api["vout"]
    ]


def test_merkle_root_single_and_odd():
    a, b, c = (double_sha256(bytes([i])) for i in range(3))
    assert merkle_root([a]) == a
    ab = double_sha256(a + b)
    cc = double_sha256(c + c)
    assert merkle_root([a, b, c]) == double_sha256(ab + cc)
    with pytest.raises(BlockParseError):
        merkle_root([])


def test_bits_to_target_genesis():
    assert bits_to_target(0x1D00FFFF) == 0xFFFF * 2 ** (8 * (0x1D - 3))


@pytest.mark.parametrize(
    "script_hex, kind",
    [
        ("76a914" + "00" * 20 + "88ac", "p2pkh"),
        ("a914" + "00" * 20 + "87", "p2sh"),
        ("0014" + "00" * 20, "p2wpkh"),
        ("0020" + "00" * 32, "p2wsh"),
        ("5120" + "00" * 32, "p2tr"),
        ("6a0b68656c6c6f", "op_return"),
        ("21" + "02" * 33 + "ac", "p2pk"),
        ("51024e73", "p2a"),
        ("5121" + "02" * 33 + "51ae", "multisig_or_bare"),
        ("deadbeef", "nonstandard"),
    ],
)
def test_classify_script(script_hex, kind):
    assert classify_script(bytes.fromhex(script_hex)) == kind
