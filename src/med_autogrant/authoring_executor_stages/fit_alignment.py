"""Build the fit alignment authoring stage document."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from med_autogrant._opl_helpers.executor_client import run_agent_execution_request

from med_autogrant.authoring_executor_helpers import (
    _build_fit_alignment_prompt,
    _build_stage_result,
    _build_stage_workspace,
    _existing_ids,
    _fresh_metadata,
    _next_versioned_id,
    _require_known_string_list,
    _require_mapping,
    _require_nonempty_string,
    _run_executor_generation,
    _validate_schema_payload,
)
from med_autogrant.workspace_projection import _build_workspace_state
from med_autogrant.workspace_reference_validation import _collect_known_ids
from med_autogrant.workspace_types import WorkspaceStateError

from . import ExecutorRunner

def build_fit_alignment_execution_document(
    *,
    document: dict[str, Any],
    input_path: str | Path,
    executor_runner: ExecutorRunner = run_agent_execution_request,
) -> dict[str, Any]:
    state = _build_workspace_state(document)
    selected_direction = state.selected_direction
    selected_question = state.selected_question
    active_argument_chain = state.active_argument_chain
    if selected_direction is None or selected_question is None or active_argument_chain is None:
        raise WorkspaceStateError("fit alignment 需要当前 workspace 已具备 direction / question / argument。")

    known_ids = sorted(_collect_known_ids(document))
    prompt = _build_fit_alignment_prompt(
        input_path=input_path,
        selected_question=selected_question,
        active_argument_chain=active_argument_chain,
        known_ids=known_ids,
    )
    domain_payload, executor_payload = _run_executor_generation(
        prompt=prompt,
        input_path=input_path,
        route_id="fit_alignment",
        executor_runner=executor_runner,
    )
    raw_fit_mapping = _require_mapping(
        domain_payload,
        "applicant_fit_mapping",
        context="fit alignment payload",
    )
    existing_fit_ids = _existing_ids(document, "applicant_fit_mappings", "fit_mapping_id")
    fit_mapping_id = _next_versioned_id("fit", existing_fit_ids)
    fit_mapping = {
        "metadata": _fresh_metadata(document),
        "fit_mapping_id": fit_mapping_id,
        "scientific_question_id": selected_question["question_id"],
        "argument_chain_id": active_argument_chain["argument_chain_id"],
        "applicant_fit_summary": _require_nonempty_string(
            raw_fit_mapping,
            "applicant_fit_summary",
            context="applicant fit mapping",
        ),
        "unique_advantage": _require_nonempty_string(
            raw_fit_mapping,
            "unique_advantage",
            context="applicant fit mapping",
        ),
        "methods_readiness": _require_nonempty_string(
            raw_fit_mapping,
            "methods_readiness",
            context="applicant fit mapping",
        ),
        "resource_readiness": _require_nonempty_string(
            raw_fit_mapping,
            "resource_readiness",
            context="applicant fit mapping",
        ),
        "risk_mitigation": _require_nonempty_string(
            raw_fit_mapping,
            "risk_mitigation",
            context="applicant fit mapping",
        ),
        "linked_evidence_ids": _require_known_string_list(
            raw_fit_mapping,
            "linked_evidence_ids",
            known_ids=set(known_ids),
            context="applicant fit mapping",
        ),
    }
    _validate_schema_payload(
        fit_mapping,
        schema_file="applicant-fit-mapping.schema.json",
        grant_run_id=document["grant_run_id"],
        workspace_id=document["workspace_id"],
        lifecycle_stage="fit_alignment",
    )

    next_workspace = _build_stage_workspace(
        document,
        stage="fit_alignment",
        updates={"applicant_fit_mappings": [fit_mapping]},
        clear=("application_drafts", "mentor_critiques", "revision_plans"),
        current_selection={
            "selected_direction_id": selected_direction["direction_id"],
            "selected_question_id": selected_question["question_id"],
            "active_fit_mapping_id": fit_mapping_id,
        },
        frozen_gates=(
            "direction_frozen",
            "scientific_question_frozen",
            "argument_chain_frozen",
            "fit_alignment_frozen",
        ),
    )

    return _build_stage_result(
        "fit_alignment",
        next_workspace,
        draft_id=None,
        execution={
            "executor": executor_payload,
            "selected_question_id": selected_question["question_id"],
            "active_fit_mapping_id": fit_mapping_id,
        },
    )



