#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGE_PATH = REPO_ROOT / "opl-package.json"
STAGE_MANIFEST_PATH = REPO_ROOT / "agent" / "stages" / "manifest.json"


def main() -> int:
    errors: list[str] = []
    try:
        pkg = json.loads(PACKAGE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"opl-package.json: unreadable JSON: {exc}")
        pkg = {}
    if pkg.get("schema_version") != "opl.package.v2" or pkg.get("identity", {}).get("id") != "mag":
        errors.append("opl-package.json: must declare opl.package.v2 identity.id == 'mag'")

    try:
        stage_manifest = json.loads(STAGE_MANIFEST_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"agent/stages/manifest.json: unreadable JSON: {exc}")
        stage_manifest = {}
    stages = stage_manifest.get("stages")
    if not isinstance(stages, list) or not stages:
        errors.append("agent/stages/manifest.json: stages must be a non-empty list")
    else:
        repo_root = REPO_ROOT.resolve()
        known_ids = {s.get("stage_id") for s in stages if isinstance(s, dict)}
        for idx, stage in enumerate(stages):
            if not isinstance(stage, dict):
                errors.append(f"stage[{idx}] must be an object")
                continue
            for field in ("policy_ref", "prompt_ref"):
                ref = stage.get(field)
                if not isinstance(ref, str) or not (REPO_ROOT / ref).resolve().is_file():
                    errors.append(f"stage[{idx}].{field}: missing repo ref: {ref!r}")
            for next_ref in stage.get("next_stage_refs", []):
                if next_ref not in known_ids:
                    errors.append(f"stage[{idx}]: unknown next_stage_ref: {next_ref!r}")
    if errors:
        print("descriptor contract check failed:")
        for e in errors:
            print(f"- {e}")
        return 1
    print("descriptor contract check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
