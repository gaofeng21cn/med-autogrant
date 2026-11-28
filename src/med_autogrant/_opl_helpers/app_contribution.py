"""Host-neutral App Contribution boundary helpers for Med Auto Grant."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import os
from pathlib import Path
import shutil
import sys
from typing import Any


def ensure_opl_client_path(repo_root: Path | None = None) -> None:
    """Locate and prepend `opl_client` SDK source onto `sys.path` when available."""
    try:
        import opl_client.helpers  # noqa: F401
        return
    except ImportError:
        pass

    root = repo_root if repo_root is not None else Path(__file__).resolve().parents[3]
    candidates: list[Path] = []
    py_client_dir = os.environ.get("OPL_PYTHON_CLIENT_DIR", "").strip()
    if py_client_dir:
        base = Path(py_client_dir).expanduser()
        candidates.extend([base / "src", base])

    fw_root = os.environ.get("OPL_FRAMEWORK_ROOT", "").strip() or os.environ.get("OPL_OWNER_REPO_ROOT", "").strip()
    if fw_root:
        candidates.append(Path(fw_root).expanduser() / "sdks" / "python-client" / "src")

    opl_bin = os.environ.get("OPL_BIN", "").strip() or shutil.which("opl") or ""
    if opl_bin:
        try:
            for parent in Path(opl_bin).expanduser().resolve().parents:
                sdk_src = parent / "sdks" / "python-client" / "src"
                if (sdk_src / "opl_client" / "__init__.py").is_file():
                    candidates.append(sdk_src)
                    break
        except OSError:
            pass

    candidates.extend([
        root.parent / "one-person-lab" / "sdks" / "python-client" / "src",
        root.parent / ".worktrees" / "opl-v2" / "sdks" / "python-client" / "src",
    ])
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
        """Resolve explicit workspace or env workspace cleanly; return None if unset or non-absolute."""
        selected = workspace if workspace is not None else os.environ.get(env_var, "")
        if not selected or not Path(selected).is_absolute():
            return None
        return Path(selected).resolve(strict=True)

    def verify_work_item_identity(
        input_value: Mapping[str, Any],
        *,
        expected_agent_ids: Iterable[str] = (),
        expected_domain_ids: Iterable[str] = (),
        require_resolved: bool = True,
    ) -> tuple[dict[str, Any], str | None]:
        """Validate optional `work_item_identity` envelope and extract domain work-item id."""
        identity = input_value.get("work_item_identity") or {}
        if not isinstance(identity, dict):
            raise AppContributionError("work_item_identity must be an object.")
        if not identity:
            return {}, None
        allowed_agents = set(expected_agent_ids)
        allowed_domains = set(expected_domain_ids)
        if require_resolved and identity.get("identity_state") != "resolved":
            raise AppContributionError("work_item_identity must have identity_state 'resolved'.")
        if allowed_agents and identity.get("agent_id") not in allowed_agents:
            raise AppContributionError("work_item_identity agent_id does not match the selected package.")
        if allowed_domains and identity.get("domain_id") not in allowed_domains:
            raise AppContributionError("work_item_identity domain_id does not match the selected package.")
        work_item_id = identity.get("domain_work_item_id") or identity.get("work_item_id")
        return identity, str(work_item_id) if isinstance(work_item_id, str) and work_item_id else None
