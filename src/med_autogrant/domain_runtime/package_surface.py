from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
from typing import Any
import uuid

from med_autogrant.artifact_bundle import build_artifact_bundle_document
from med_autogrant.final_package import build_final_package_document
from med_autogrant.final_package_validation import _validate_required_final_package_fields
from med_autogrant.hosted_contract_bundle import build_hosted_contract_bundle_document
from med_autogrant.submission_ready import build_submission_ready_package_document
from med_autogrant.domain_entry_contract import build_domain_entry_contract
from med_autogrant.workspace_projection import _require_workspace_context

from med_autogrant.domain_runtime.contracts import (
    build_hosted_authoring_contract as _build_hosted_authoring_contract,
    build_operator_contract as _build_operator_contract,
    build_runtime_state_contract as _build_runtime_state_contract,
    build_runtime_substrate_contract as _build_runtime_substrate_contract,
    build_schema_contract as _build_schema_contract,
    read_current_program_contract as _read_current_program_contract,
    read_program_id as _read_program_id,
    validate_contract_schema as _validate_contract_schema,
    validate_hosted_contract_bundle as _validate_hosted_contract_bundle,
)
from med_autogrant.domain_runtime.io import (
    PACKAGE_BUNDLE_FILENAMES,
    _exclusive_package_dir_lock,
    _guard_artifact_bundle_output_identity,
    _guard_final_package_output_identity,
    _guard_hosted_contract_output_identity,
    _guard_not_partial_bundle_member,
    _guard_submission_ready_package_output_identity,
    _read_artifact_bundle,
    _read_final_package,
    _recover_pending_package_dir,
    _write_artifact_bundle_output,
    _write_final_package_output,
    _write_hosted_contract_bundle_output,
    _write_submission_ready_package_output,
)
from med_autogrant.domain_runtime.shared import SUBMISSION_READY_PACKAGE_SCHEMA_FILE
from med_autogrant.workspace_types import WorkspaceFileError, WorkspaceStateError


def _sync_directory(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


_COMMIT_MARKER_NAME = ".committed"


def _write_commit_marker(pending: Path) -> None:
    # Writing and fsyncing the commit marker is the atomic commit point for delivery.
    marker = pending / _COMMIT_MARKER_NAME
    fd = os.open(str(marker), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        os.write(fd, b"committed\n")
        os.fsync(fd)
    finally:
        os.close(fd)
    _sync_directory(pending)


def _recover_delivery(pending: Path, targets: tuple[Path, ...]) -> None:
    if not pending.is_dir():
        return
    if (pending / _COMMIT_MARKER_NAME).exists():
        # Bundle commit marker is durable: finish forward rather than rolling back a complete version.
        _finish_delivery(pending)
        return
    # Only undo files actually promoted by this writer. Keep concurrent replacements.
    for dest in targets:
        candidate = pending / ("new-" + dest.name)
        if not dest.exists() or not candidate.samefile(dest):
            continue
        old = pending / ("old-" + dest.name)
        if old.exists():
            os.replace(old, dest)
        else:
            dest.unlink()
    if targets:
        _sync_directory(targets[0].parent)
    _finish_delivery(pending)


def _finish_delivery(pending: Path) -> None:
    done = pending.with_name(f"{pending.name}.done-{uuid.uuid4().hex}")
    os.rename(pending, done)
    _sync_directory(done.parent)
    shutil.rmtree(done, ignore_errors=True)


def _publish_delivery(pending: Path, pairs: dict[Path, Path]) -> None:
    # Prepare hard links before exposing the recoverable phase under the writer lock.
    # Atomic commit point is durable creation of pending/.committed after all replaces verify.
    scratch = pending.with_name(f"{pending.name}.preparing-{uuid.uuid4().hex}")
    scratch.mkdir(mode=0o700)
    try:
        for dest, staged in pairs.items():
            with staged.open("rb") as handle:
                os.fsync(handle.fileno())
            os.link(staged, scratch / ("new-" + dest.name))
            if dest.exists():
                os.link(dest, scratch / ("old-" + dest.name))
        _sync_directory(scratch)
        os.rename(scratch, pending)
        _sync_directory(pending.parent)
        try:
            for dest, staged in pairs.items():
                os.replace(staged, dest)
            _sync_directory(next(iter(pairs)).parent)
            for dest in pairs:
                if not dest.samefile(pending / ("new-" + dest.name)):
                    raise OSError(f"Delivery changed while publishing {dest}")
            _write_commit_marker(pending)
        except BaseException:
            _recover_delivery(pending, tuple(pairs))
            raise
        _finish_delivery(pending)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def _verify_staged_package_identity(
    staged_files: dict[str, Path],
    *,
    grant_run_id: str,
    workspace_id: str,
    draft_id: str,
    program_id: str,
    lifecycle_stage: str,
) -> None:
    for label, staged_path in staged_files.items():
        payload = json.loads(staged_path.read_text(encoding="utf-8"))
        exec_id = payload.get("execution_identity") if isinstance(payload.get("execution_identity"), dict) else {}
        obs_run = payload.get("grant_run_id", exec_id.get("grant_run_id"))
        obs_ws = payload.get("workspace_id", exec_id.get("workspace_id"))
        obs_draft = payload.get("draft_id", exec_id.get("draft_id"))
        if (obs_run, obs_ws, obs_draft) != (grant_run_id, workspace_id, draft_id):
            raise WorkspaceStateError(
                f"staged {label} identity 不一致: {(obs_run, obs_ws, obs_draft)} != {(grant_run_id, workspace_id, draft_id)}",
                errors=[],
                grant_run_id=grant_run_id,
                workspace_id=workspace_id,
                lifecycle_stage=lifecycle_stage,
            )
        if label in {"hosted_contract_bundle", "submission_ready_package"}:
            obs_prog = payload.get("program_id", exec_id.get("program_id"))
            if obs_prog != program_id:
                raise WorkspaceStateError(
                    f"staged {label} program_id 不一致: {obs_prog} != {program_id}",
                    errors=[],
                    grant_run_id=grant_run_id,
                    workspace_id=workspace_id,
                    lifecycle_stage=lifecycle_stage,
                )


def _build_hosted_contract_bundle(final_package: dict[str, Any]) -> tuple[dict[str, Any], str]:
    current_program_contract = _read_current_program_contract()
    program_id = _read_program_id()
    hosted_contract_bundle = build_hosted_contract_bundle_document(
        final_package=final_package,
        program_id=program_id,
        runtime_substrate_contract=_build_runtime_substrate_contract(
            current_program_contract=current_program_contract,
        ),
        runtime_state_contract=_build_runtime_state_contract(),
        operator_contract=_build_operator_contract(),
        domain_entry_contract=build_domain_entry_contract(),
        schema_contract=_build_schema_contract(),
        authoring_contract=_build_hosted_authoring_contract(),
    )
    _validate_hosted_contract_bundle(
        hosted_contract_bundle,
        grant_run_id=final_package["grant_run_id"],
        workspace_id=final_package["workspace_id"],
        lifecycle_stage=final_package["lifecycle_stage"],
    )
    return hosted_contract_bundle, program_id


def build_final_package(
    self,
    *,
    input_path: str | Path,
    artifact_bundle_path: str | Path,
    output_path: str | Path,
) -> dict[str, Any]:
    document = self._load_workspace(input_path)
    context = _require_workspace_context(document)
    active_draft = context.active_draft
    artifact_bundle = _read_artifact_bundle(
        artifact_bundle_path,
        grant_run_id=document["grant_run_id"],
        workspace_id=document["workspace_id"],
        draft_id=active_draft["draft_id"],
        lifecycle_stage=document.get("lifecycle_stage"),
    )
    final_package = build_final_package_document(
        document=document,
        artifact_bundle=artifact_bundle,
    )
    resolved_output_path = Path(output_path).expanduser().resolve()
    with _exclusive_package_dir_lock(resolved_output_path.parent):
        _recover_pending_package_dir(resolved_output_path.parent)
        _guard_not_partial_bundle_member(
            resolved_output_path,
            label="final package",
            grant_run_id=final_package["grant_run_id"],
            workspace_id=final_package["workspace_id"],
            lifecycle_stage=final_package["lifecycle_stage"],
        )
        _guard_final_package_output_identity(
            resolved_output_path,
            grant_run_id=final_package["grant_run_id"],
            workspace_id=final_package["workspace_id"],
            draft_id=final_package["draft_id"],
            lifecycle_stage=final_package["lifecycle_stage"],
        )
        _write_final_package_output(resolved_output_path, final_package)
    return {
        "ok": True,
        "status": final_package.get("status", "completed"),
        "next_stage_may_start": True,
        "quality_debt": final_package.get("quality_debt"),
        "command": "build-final-package",
        "grant_run_id": final_package["grant_run_id"],
        "workspace_id": final_package["workspace_id"],
        "draft_id": final_package["draft_id"],
        "lifecycle_stage": final_package["lifecycle_stage"],
        "output_path": str(resolved_output_path),
        "final_package": final_package,
    }

def build_hosted_contract_bundle(
    self,
    *,
    final_package_path: str | Path,
    output_path: str | Path,
) -> dict[str, Any]:
    final_package = _read_final_package(final_package_path)
    _validate_required_final_package_fields(final_package)
    hosted_contract_bundle, program_id = _build_hosted_contract_bundle(final_package)
    resolved_output_path = Path(output_path).expanduser().resolve()
    with _exclusive_package_dir_lock(resolved_output_path.parent):
        _recover_pending_package_dir(resolved_output_path.parent)
        _guard_not_partial_bundle_member(
            resolved_output_path,
            label="hosted contract bundle",
            grant_run_id=final_package["grant_run_id"],
            workspace_id=final_package["workspace_id"],
            lifecycle_stage=final_package["lifecycle_stage"],
        )
        _guard_hosted_contract_output_identity(
            resolved_output_path,
            grant_run_id=final_package["grant_run_id"],
            workspace_id=final_package["workspace_id"],
            draft_id=final_package["draft_id"],
            program_id=program_id,
        )
        _write_hosted_contract_bundle_output(resolved_output_path, hosted_contract_bundle)
    return {
        "ok": True,
        "command": "build-hosted-contract-bundle",
        "grant_run_id": final_package["grant_run_id"],
        "workspace_id": final_package["workspace_id"],
        "draft_id": final_package["draft_id"],
        "output_path": str(resolved_output_path),
        "hosted_contract_bundle": hosted_contract_bundle,
    }

def build_submission_ready_package(
    self,
    *,
    input_path: str | Path,
    output_dir: str | Path,
) -> dict[str, Any]:
    document = self._load_workspace(input_path)
    artifact_bundle = build_artifact_bundle_document(document=document)
    final_package = build_final_package_document(
        document=document,
        artifact_bundle=artifact_bundle,
    )
    hosted_contract_bundle, program_id = _build_hosted_contract_bundle(final_package)
    submission_ready_package = build_submission_ready_package_document(
        document=document,
        artifact_bundle=artifact_bundle,
        final_package=final_package,
        hosted_contract_bundle=hosted_contract_bundle,
        program_id=program_id,
    )
    _validate_contract_schema(
        submission_ready_package,
        schema_file=SUBMISSION_READY_PACKAGE_SCHEMA_FILE,
        context="submission_ready_package",
        grant_run_id=final_package["grant_run_id"],
        workspace_id=final_package["workspace_id"],
        lifecycle_stage=final_package["lifecycle_stage"],
    )

    resolved_output_dir = Path(output_dir).expanduser().resolve()
    artifact_bundle_path = resolved_output_dir / "artifact-bundle.json"
    final_package_path = resolved_output_dir / "final-package.json"
    hosted_contract_bundle_path = resolved_output_dir / "hosted-contract-bundle.json"
    submission_ready_package_path = resolved_output_dir / "submission-ready-package.json"
    target_paths = {
        "artifact_bundle": artifact_bundle_path,
        "final_package": final_package_path,
        "hosted_contract_bundle": hosted_contract_bundle_path,
        "submission_ready_package": submission_ready_package_path,
    }

    with _exclusive_package_dir_lock(resolved_output_dir):
        pending = resolved_output_dir.with_name(f".{resolved_output_dir.name}.pending")
        _recover_delivery(pending, tuple(target_paths.values()))
        _guard_artifact_bundle_output_identity(
            artifact_bundle_path,
            grant_run_id=artifact_bundle["grant_run_id"],
            workspace_id=artifact_bundle["workspace_id"],
            draft_id=artifact_bundle["draft_id"],
            lifecycle_stage=artifact_bundle["lifecycle_stage"],
        )
        _guard_final_package_output_identity(
            final_package_path,
            grant_run_id=final_package["grant_run_id"],
            workspace_id=final_package["workspace_id"],
            draft_id=final_package["draft_id"],
            lifecycle_stage=final_package["lifecycle_stage"],
        )
        _guard_hosted_contract_output_identity(
            hosted_contract_bundle_path,
            grant_run_id=final_package["grant_run_id"],
            workspace_id=final_package["workspace_id"],
            draft_id=final_package["draft_id"],
            program_id=program_id,
        )
        _guard_submission_ready_package_output_identity(
            submission_ready_package_path,
            grant_run_id=final_package["grant_run_id"],
            workspace_id=final_package["workspace_id"],
            draft_id=final_package["draft_id"],
            program_id=program_id,
        )

        staging_dir = resolved_output_dir.parent / (
            f".{resolved_output_dir.name}.staging-{os.getpid()}-{uuid.uuid4().hex[:8]}"
        )
        staging_dir.mkdir(parents=True, exist_ok=False)
        try:
            staged_paths = {
                key: staging_dir / dest.name for key, dest in target_paths.items()
            }
            _write_artifact_bundle_output(staged_paths["artifact_bundle"], artifact_bundle)
            _write_final_package_output(staged_paths["final_package"], final_package)
            _write_hosted_contract_bundle_output(staged_paths["hosted_contract_bundle"], hosted_contract_bundle)
            _write_submission_ready_package_output(staged_paths["submission_ready_package"], submission_ready_package)

            _verify_staged_package_identity(
                staged_paths,
                grant_run_id=final_package["grant_run_id"],
                workspace_id=final_package["workspace_id"],
                draft_id=final_package["draft_id"],
                program_id=program_id,
                lifecycle_stage=final_package["lifecycle_stage"],
            )

            if not resolved_output_dir.exists():
                _sync_directory(staging_dir)
                os.replace(staging_dir, resolved_output_dir)
                _sync_directory(resolved_output_dir.parent)
            else:
                try:
                    _publish_delivery(pending, {dest: staged_paths[key] for key, dest in target_paths.items()})
                except OSError as exc:
                    raise WorkspaceFileError(f"提交申请材料失败 {resolved_output_dir}") from exc
        finally:
            if staging_dir.exists():
                shutil.rmtree(staging_dir, ignore_errors=True)
    return {
        "ok": True,
        "status": (
            "completed"
            if submission_ready_package["readiness_verdict"] == "candidate_ready_for_review"
            else "completed_with_quality_debt"
        ),
        "next_stage_may_start": True,
        "quality_debt": (
            None
            if submission_ready_package["readiness_verdict"] == "candidate_ready_for_review"
            else {
                "status": "recorded_non_blocking",
                "reasons": [
                    item["issue_id"]
                    for item in submission_ready_package["blocking_issues"]
                    if isinstance(item, dict) and isinstance(item.get("issue_id"), str)
                ],
                "blocks_stage_transition": False,
                "blocks_submission_ready_claim": True,
                "semantic_route_owner": "decisive_codex_attempt",
            }
        ),
        "command": "build-submission-ready-package",
        "grant_run_id": final_package["grant_run_id"],
        "workspace_id": final_package["workspace_id"],
        "draft_id": final_package["draft_id"],
        "lifecycle_stage": final_package["lifecycle_stage"],
        "terminal_ready_claim_authorized": False,
        "next_quality_attempt_role": "reviewer",
        "output_dir": str(resolved_output_dir),
        "output_paths": {
            "artifact_bundle": str(artifact_bundle_path),
            "final_package": str(final_package_path),
            "hosted_contract_bundle": str(hosted_contract_bundle_path),
            "submission_ready_package": str(submission_ready_package_path),
        },
        "submission_ready_package": submission_ready_package,
    }
