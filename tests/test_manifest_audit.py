"""Manifest audit: superseded failures are reported as such, anything else is unexpected."""
import json

from src.provenance import audit_manifests, build_manifest, utc_now_iso


def _manifest(root, run_id, path, content):
    f = root / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(content, encoding="utf-8", newline="\n")
    m = build_manifest(run_id=run_id, experiment="T", started_at=utc_now_iso(), config={}, files=[f])
    for a in m["artefacts"]:
        a["path"] = path  # relative to the temporary root
    (root / "data/manifests").mkdir(parents=True, exist_ok=True)
    (root / "data/manifests" / f"{run_id}.json").write_text(json.dumps(m), encoding="utf-8")


def test_audit_classifies(tmp_path):
    _manifest(tmp_path, "E900-1", "results/a.txt", "a")
    _manifest(tmp_path, "E900-2", "results/shared.txt", "old")
    _manifest(tmp_path, "E900-3", "results/b.txt", "b")
    (tmp_path / "results/shared.txt").write_text("new", encoding="utf-8")   # later run overwrote a shared path
    (tmp_path / "results/b.txt").write_text("tampered", encoding="utf-8")
    (tmp_path / "data/manifests/SUPERSEDED.json").write_text(json.dumps(
        {"superseded": [{"run_id": "E900-2", "superseded_by": "E900-4", "reason": "figure re-rendered"}]}))
    r = audit_manifests(tmp_path)
    assert r["verified"] == ["E900-1"]
    assert [s["run_id"] for s in r["superseded"]] == ["E900-2"]
    assert [u["run_id"] for u in r["unexpected"]] == ["E900-3"]
