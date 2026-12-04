"""Host-neutral App Contribution boundary helpers for Med Auto Grant."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import os
from pathlib import Path
import sys
from typing import Any


def ensure_opl_client_path(repo_root: Path | None = None) -> None:
    """Locate `opl_client` when invoked outside `opld` (which injects PYTHONPATH)."""
    try:
        import opl_client.helpers  # noqa: F401
        return
    except ImportError:
        pass

    root = repo_root if repo_root is not None else Path(__file__).resolve().parents[3]
    candidates: list[Path] = []
    for env_key in ("OPL_PYTHON_CLIENT_DIR", "OPL_PYTHON_SDK_ROOT"):
        env_val = os.environ.get(env_key, "").strip()
        if env_val:
            base = Path(env_val).expanduser()
            candidates.extend([base / "src", base])
    fw_root = os.environ.get("OPL_FRAMEWORK_ROOT", "").strip()
    if fw_root:
        candidates.append(Path(fw_root).expanduser() / "sdks" / "python-client" / "src")
    candidates.append(root.parent / "one-person-lab" / "sdks" / "python-client" / "src")

    for candidate in candidates:
        if (candidate / "opl_client" / "__init__.py").is_file():
            resolved = str(candidate.resolve())
            if resolved not in sys.path:
                sys.path.insert(0, resolved)
            return


ensure_opl_client_path()

try:
    from opl_client.helpers import (
        AppContributionError,
        resolve_workspace_root,
        verify_work_item_identity,
    )
except ImportError:
    class AppContributionError(ValueError):
        """Domain-neutral App contribution validation or boundary error."""

        def __init__(self, message: str, *, reason_code: str = "app_contribution_invalid") -> None:
            super().__init__(message)
            self.reason_code = reason_code

    def resolve_workspace_root(workspace: str | None = None, *, env_var: str = "OPL_PROFILE_WORKSPACE") -> Path | None:
        selected = workspace if workspace is not None else os.environ.get(env_var, "")
        return Path(selected).resolve(strict=True) if selected and Path(selected).is_absolute() else None

    def verify_work_item_identity(
        input_value: Mapping[str, Any],
        *,
        expected_agent_ids: Iterable[str] = (),
        expected_domain_ids: Iterable[str] = (),
        require_resolved: bool = True,
    ) -> tuple[dict[str, Any], str | None]:
        identity = input_value.get("work_item_identity") or {}
        if not isinstance(identity, dict):
            raise AppContributionError("work_item_identity must be an object.")
        if not identity:
            return {}, None
        if require_resolved and identity.get("identity_state") != "resolved":
            raise AppContributionError("work_item_identity must have identity_state 'resolved'.")
        if expected_agent_ids and identity.get("agent_id") not in set(expected_agent_ids):
            raise AppContributionError("work_item_identity agent_id does not match the selected package.")
        if expected_domain_ids and identity.get("domain_id") not in set(expected_domain_ids):
            raise AppContributionError("work_item_identity domain_id does not match the selected package.")
        wid = identity.get("domain_work_item_id") or identity.get("work_item_id")
        return identity, str(wid) if isinstance(wid, str) and wid else None
