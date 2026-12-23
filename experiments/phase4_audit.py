"""Offline preservation audit. Reports paths and rule names, never secret values."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from src.llm.settings import load_settings
from src.provenance import REPO_ROOT, build_manifest, make_run_id, utc_now_iso, verify_manifest, write_json


def run():
    started, run_id = utc_now_iso(), make_run_id("P4AUDIT")
    manifests = []
    superseded = {r["run_id"]: r for r in json.loads((REPO_ROOT / "data/manifests/SUPERSEDED.json").read_text())["superseded"]}
    for p in sorted((REPO_ROOT / "data/manifests").glob("*.json")):
        obj = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(obj, dict) or "artefacts" not in obj:
            continue
        problems = verify_manifest(obj)
        for a in obj["artefacts"]:
            f = REPO_ROOT / a["path"]
            if f.exists() and f.stat().st_size != a["bytes"]:
                problems.append("size mismatch: " + a["path"])
        manifests.append({"path": p.relative_to(REPO_ROOT).as_posix(), "artefacts": len(obj["artefacts"]),
                          "problems": problems, "superseded_record": superseded.get(obj.get("run_id"))})
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=REPO_ROOT).decode("utf-8").split("\0")
    changed = sorted(set(filter(None, git("diff", "--name-only", "-z") +
                                      git("ls-files", "--others", "--exclude-standard", "-z"))))
    rules = {
        "private_key": r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
        "provider_token": r"\b(?:gsk_|sk-proj-|AIza)[A-Za-z0-9_-]{24,}",
        "aws_key": r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b",
        "presigned_url": r"https?://[^\s\"<>]+[?&]X-Amz-Signature=",
        "literal_secret_assignment": r'''(?im)^\s*(?:GROQ_API_KEY|GEMINI_API_KEY|FI_SECRET_KEY|FI_API_KEY)\s*=\s*["']?[A-Za-z0-9_-]{16,}''',
    }
    inventory = []
    for name in changed:
        p = REPO_ROOT / name
        if not p.is_file():
            inventory.append({"path": name, "deleted": True})
            continue
        body = p.read_bytes()
        matches = [rule for rule, pattern in rules.items() if re.search(pattern, body.decode("utf-8", errors="replace"))]
        inventory.append({"path": name, "bytes": len(body), "flags": matches,
                          "bulky": len(body) > 5_000_000,
                          "restricted_path": name.startswith(("data/raw/", "data/processed/", "data/state/", "secrets/"))
                          or (Path(name).name.startswith(".env") and name != ".env.example")})
    ignored = {}
    for name in (".env", "data/raw/probe", "data/state/probe.sqlite", "models/probe", "docs/checkpoints/phase3_checkpoint.md"):
        r = subprocess.run(["git", "check-ignore", name], cwd=REPO_ROOT, capture_output=True)
        ignored[name] = r.returncode == 0
    result = {"run_id": run_id, "manifests": manifests, "inventory": inventory, "ignored": ignored,
              "settings": load_settings().public_summary(),
              "scope": "Automated credential-pattern, size, exclusion and checksum audit; manual content review also required.",
              "network_requests": 0, "personal_cost_usd": 0}
    out = write_json(REPO_ROOT / "results/processed/phase4_audit" / f"{run_id}.json", result)
    write_json(REPO_ROOT / "data/manifests" / f"{run_id}.json", build_manifest(
        run_id=run_id, experiment="phase4_preservation_audit", started_at=started, config={}, files=[out]))
    print(json.dumps({"report": str(out.relative_to(REPO_ROOT)), "manifests": len(manifests),
                      "manifest_problems": sum(bool(m["problems"]) for m in manifests), "paths": len(inventory),
                      "flagged_paths": [x["path"] for x in inventory if x.get("flags") or x.get("bulky") or x.get("restricted_path")],
                      "ignored": ignored, "settings": result["settings"]}, indent=2))


if __name__ == "__main__":
    run()
