#!/usr/bin/env python3
"""Thin contribution handler for MAG's shared owner entry."""
from __future__ import annotations

import json
from pathlib import Path
import sys

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SRC_DIR = _REPO_ROOT / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from med_autogrant._opl_helpers.app_contribution import (  # noqa: E402
    AppContributionError,
    ensure_opl_client_path,
    resolve_workspace_root,
)

ensure_opl_client_path(_REPO_ROOT)

try:
    from opl_client import helpers as _opl_helpers  # noqa: E402
    from opl_client.helpers import read_stdin_json, write_json_stdout  # noqa: E402
    action_response_envelope = getattr(_opl_helpers, "action_response_envelope", None)
except ImportError:
    action_response_envelope = None

    def read_stdin_json() -> dict[str, object]:
        raw = sys.stdin.read().strip()
        if not raw:
            return {}
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("Expected JSON object on stdin")
        return parsed

    def write_json_stdout(payload: dict[str, object]) -> None:
        sys.stdout.write(json.dumps(payload, separators=(",", ":")) + "\n")
        sys.stdout.flush()

from med_autogrant.app_contribution import (  # noqa: E402
    NOTE_ACTION,
    _selected_source,
    read_contribution,
    record_review,
)
from med_autogrant.workspace_types import WorkspaceError  # noqa: E402

RESPONSE_SCHEMA_VERSION = "opl-package-app-contribution-response.v1"

_READ_REF_TO_VIEW = {
    "mag.workspace.v1#route": "route",
    "mag.workspace.v1#quality": "quality",
}


def main() -> int:
    cli_operation = sys.argv[1] if len(sys.argv) > 1 else None
    is_execute = cli_operation == "note"
    requested_action_id: str | None = NOTE_ACTION if cli_operation == "note" else None
    exit_code = 0
    try:
        payload = read_stdin_json()
        is_envelope = (
            cli_operation is None
            and (
                payload.get("schema_version") == "opl-package-app-contribution-request.v1"
                or payload.get("operation") in ("read", "execute")
            )
        )
        raw_envelope_action: object = None
        if is_envelope and payload.get("operation") == "execute":
            is_execute = True
            raw_envelope_action = payload.get("action_id")
            if raw_envelope_action is None or raw_envelope_action == "":
                raw_envelope_action = payload.get("ref")
            requested_action_id = (
                raw_envelope_action
                if isinstance(raw_envelope_action, str) and raw_envelope_action
                else None
            )

        try:
            root = resolve_workspace_root()
        except OSError as error:
            raise ValueError("请先选择已登记基金工作区。") from error
        if root is None:
            raise ValueError("请先选择已登记基金工作区。")

        if is_envelope:
            envelope_op = payload.get("operation")
            if envelope_op == "execute":
                if raw_envelope_action != NOTE_ACTION:
                    raise ValueError(f"未知 MAG 审阅动作: {raw_envelope_action!r}")
                raw_input = payload.get("payload")
                if not isinstance(raw_input, dict):
                    raw_input = payload.get("input") if isinstance(payload.get("input"), dict) else {}
                source = _selected_source(root, raw_input, "route")
                result = {
                    "schema_version": RESPONSE_SCHEMA_VERSION,
                    "ok": True,
                    "operation": "execute",
                    "ref": NOTE_ACTION,
                    "state": "ready",
                    "result": record_review(
                        input_path=source,
                        **{
                            key: raw_input.get(key)
                            for key in ("workspace_id", "grant_run_id", "revision", "request_id", "note")
                        },
                    ),
                }
            elif envelope_op == "read":
                ref = payload.get("ref")
                view = _READ_REF_TO_VIEW.get(ref) if isinstance(ref, str) else None
                if view is None:
                    raise ValueError(f"未知 MAG 审阅视图: {ref!r}")
                raw_input = payload.get("input") if isinstance(payload.get("input"), dict) else {}
                result = read_contribution(root, raw_input, view)
            else:
                raise ValueError("未知 MAG 审阅操作。")
        else:
            operation = cli_operation or "route"
            if operation == "note":
                source = _selected_source(root, payload, "route")
                result = {
                    "schema_version": RESPONSE_SCHEMA_VERSION,
                    "ok": True,
                    "operation": "execute",
                    "ref": NOTE_ACTION,
                    "state": "ready",
                    "result": record_review(
                        input_path=source,
                        **{
                            key: payload.get(key)
                            for key in ("workspace_id", "grant_run_id", "revision", "request_id", "note")
                        },
                    ),
                }
            elif operation in ("route", "quality"):
                result = read_contribution(root, payload, operation)
            else:
                raise ValueError("未知 MAG 审阅操作。")
    except (AppContributionError, WorkspaceError, OSError, ValueError, TypeError, KeyError) as error:
        if is_execute:
            exit_code = 2
            result = {
                "schema_version": RESPONSE_SCHEMA_VERSION,
                "ok": False,
                "operation": "execute",
                "ref": requested_action_id,
                "error": {"message": str(error)},
            }
        else:
            result = {"state": "unavailable", "reason": str(error)}
    write_json_stdout(result)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
