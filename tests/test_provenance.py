"""Tests for provenance utilities."""

from __future__ import annotations

import gzip
import hashlib
import json
import re

from src.provenance import (
    build_manifest,
    canonical_json,
    environment_snapshot,
    gzip_deterministic,
    make_run_id,
    sha256_bytes,
    sha256_file,
    utc_now_iso,
    verify_manifest,
    write_json,
)


def test_sha256_helpers(tmp_path):
    p = tmp_path / "x.bin"
    p.write_bytes(b"hello")
    expected = hashlib.sha256(b"hello").hexdigest()
    assert sha256_bytes(b"hello") == expected
    assert sha256_file(p) == expected


def test_gzip_is_deterministic_and_lossless():
    data = b"block" * 1000
    a, b = gzip_deterministic(data), gzip_deterministic(data)
    assert a == b
    assert gzip.decompress(a) == data


def test_timestamps_and_run_ids():
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", utc_now_iso())
    assert re.fullmatch(r"E999-\d{8}T\d{6}Z", make_run_id("E999"))


def test_canonical_json_is_stable():
    assert canonical_json({"b": 1, "a": 2}) == canonical_json({"a": 2, "b": 1})
    assert canonical_json({"a": 1}).endswith("\n")


def test_manifest_roundtrip_and_tamper_detection(tmp_path):
    f = write_json(tmp_path / "out.json", {"k": 1})
    m = build_manifest(run_id="R", experiment="test", started_at=utc_now_iso(),
                       config={"seed": 1}, files=[f])
    json.dumps(m)
    assert m["artefacts"][0]["bytes"] == f.stat().st_size
    # Manifest paths are absolute here (tmp outside repo), so verify against "/".
    assert verify_manifest(m, root="/") == []
    f.write_text("tampered")
    assert verify_manifest(m, root="/") and "mismatch" in verify_manifest(m, root="/")[0]


def test_environment_snapshot_has_key_fields():
    env = environment_snapshot()
    assert env["python"].startswith("3.12")
    assert env["packages"]["agent-learning-kit"] == "0.3.8"
    assert "commit" in env["git"]
