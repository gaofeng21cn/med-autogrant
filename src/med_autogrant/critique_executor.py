from __future__ import annotations

import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any

from med_autogrant.app_contribution import current_review_feedback
from med_autogrant.critique_policy import (
    build_policy_prompt_lines,
    resolve_critique_policy_from_document,
)
from med_autogrant.domain_executor_client import ExecutorRunner, run_domain_executor
from med_autogrant.domain_runtime.contracts import validate_contract_schema
from med_autogrant.schema_loader import SchemaStore
from med_autogrant.workspace_projection import _build_workspace_state
from med_autogrant.workspace_reference_validation import _collect_known_ids
from med_autogrant.workspace_types import WorkspaceStateError
from med_autogrant.workspace_validation import validate_workspace_document
from med_autogrant._opl_helpers.executor_client import run_agent_execution_request
from med_autogrant._opl_helpers.review_provenance import (
    build_independent_review_evidence as _framework_build_independent_review_evidence,
)


EXECUTABLE_REVISION_OPERATIONS = ("replace_draft_section", "replace_draft_sections")
DEFAULT_CRITIQUE_EXECUTOR_KIND = "codex_cli"
RETIRED_EXECUTOR_KINDS = ("hermes_agent",)
SUPPORTED_CRITIQUE_EXECUTOR_KINDS = (DEFAULT_CRITIQUE_EXECUTOR_KIND,)
CRITIQUE_ENTRY_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "drafting": ("initial_draft_review",),
    "revision": ("post_revision_rereview",),
    "critique": ("post_revision_rereview",),
}

def build_critique_execution_document(
    *,
    document: dict[str, Any],
    input_path: str | Path,
    executor_kind: str | None = None,
    executor_runner: ExecutorRunner = run_agent_execution_request,
) -> dict[str, Any]:
    state = _build_workspace_state(document)
    critique_context = _build_critique_context(document=document, state=state)
    prompt = _build_critique_prompt(context=critique_context, input_path=input_path)
    payload, executor_payload = _run_critique_generation(
        prompt=prompt,
        input_path=input_path,
        executor_kind=executor_kind,
        executor_runner=executor_runner,
    )
    critique = _normalize_mentor_critique(
        critique_context=critique_context,
        executor_payload=executor_payload,
        payload=_require_object(payload, "mentor_critique"),
    )
    revision_plan = _normalize_revision_plan(
        critique_context=critique_context,
        critique=critique,
        payload=_require_object(payload, "revision_plan"),
    )

    critique_workspace = deepcopy(document)
    critique_workspace["lifecycle_stage"] = "critique"
    critique_workspace.setdefault("mentor_critiques", []).append(critique)
    critique_workspace.setdefault("revision_plans", []).append(revision_plan)
    current_selection = critique_workspace.setdefault("current_selection", {})
    current_selection["active_revision_plan_id"] = revision_plan["revision_plan_id"]

    validation = validate_workspace_document(critique_workspace)
    if not validation.ok:
        first_issue = validation.errors[0]
        raise WorkspaceStateError(
            f"{first_issue.path}: {first_issue.message}",
            errors=validation.errors,
            grant_run_id=critique_workspace.get("grant_run_id"),
            workspace_id=critique_workspace.get("workspace_id"),
            lifecycle_stage=critique_workspace.get("lifecycle_stage"),
        )

    return {
        "grant_run_id": critique_workspace["grant_run_id"],
        "workspace_id": critique_workspace["workspace_id"],
        "draft_id": critique_context["draft_id"],
        "active_revision_plan_id": revision_plan["revision_plan_id"],
        "lifecycle_stage": critique_workspace["lifecycle_stage"],
        "critique_execution": {
            "executor": executor_payload,
            "critique_id": critique["critique_id"],
            "active_revision_plan_id": revision_plan["revision_plan_id"],
            "reviewed_revision_plan_id": critique.get("reviewed_revision_plan_id"),
            "verdict": critique["verdict"],
        },
        "critique_workspace": critique_workspace,
    }


def _run_critique_generation(
    *,
    prompt: str,
    input_path: str | Path,
    executor_kind: str | None,
    executor_runner: ExecutorRunner,
) -> tuple[dict[str, Any], dict[str, Any]]:
    resolved_executor_kind = _resolve_critique_executor_kind(executor_kind)
    return run_domain_executor(
        prompt=prompt,
        input_path=input_path,
        executor_kind=resolved_executor_kind,
        route_id="critique",
        closeout_surface_kind="domain_stage_closeout_packet",
        domain_output_kind="mag_critique_output",
        executor_runner=executor_runner,
    )


def _resolve_critique_executor_kind(executor_kind: str | None) -> str:
    if executor_kind is None:
        return DEFAULT_CRITIQUE_EXECUTOR_KIND
    normalized = str(executor_kind).strip()
    if normalized in RETIRED_EXECUTOR_KINDS:
        raise WorkspaceStateError(
            f"{normalized} 已退休，仅保留只读 Git provenance；当前只允许 {', '.join(SUPPORTED_CRITIQUE_EXECUTOR_KINDS)}。"
        )
    if normalized in SUPPORTED_CRITIQUE_EXECUTOR_KINDS:
        return normalized
    raise WorkspaceStateError(
        "execute-critique-pass 不支持该 executor_kind："
        f"{normalized}。当前只允许 {', '.join(SUPPORTED_CRITIQUE_EXECUTOR_KINDS)}。"
    )


def _resolve_critique_entry_mode(*, document: dict[str, Any], state: Any) -> str:
    lifecycle_stage = str(document.get("lifecycle_stage") or "").strip()
    if bool((document.get("gates") or {}).get("presubmission_frozen")):
        raise WorkspaceStateError(
            "gates.presubmission_frozen=true 时 execute-critique-pass 必须 fail-closed。",
            errors=[],
            grant_run_id=document.get("grant_run_id"),
            workspace_id=document.get("workspace_id"),
            lifecycle_stage=document.get("lifecycle_stage"),
        )
    allowed_modes = CRITIQUE_ENTRY_TRANSITIONS.get(lifecycle_stage)
    if not allowed_modes:
        raise WorkspaceStateError(
            f"execute-critique-pass 只允许从 drafting 或已完成修订的 revision/critique 进入，当前为 {lifecycle_stage or 'unknown'}。",
            errors=[],
            grant_run_id=document.get("grant_run_id"),
            workspace_id=document.get("workspace_id"),
            lifecycle_stage=document.get("lifecycle_stage"),
        )
    if state.selected_question is None or state.active_argument_chain is None or state.active_fit_mapping is None:
        raise WorkspaceStateError(
            "critique pass 缺少 question / argument / fit 上下文。",
            errors=[],
            grant_run_id=document.get("grant_run_id"),
            workspace_id=document.get("workspace_id"),
            lifecycle_stage=document.get("lifecycle_stage"),
        )
    if state.active_draft is None:
        raise WorkspaceStateError(
            "critique pass 缺少 active draft。",
            errors=[],
            grant_run_id=document.get("grant_run_id"),
            workspace_id=document.get("workspace_id"),
            lifecycle_stage=document.get("lifecycle_stage"),
        )
    if "initial_draft_review" in allowed_modes:
        return "initial_draft_review"

    if state.active_revision_plan is None or state.active_critique is None:
        raise WorkspaceStateError(
            "revision -> critique re-review 缺少 active revision / critique 上下文。",
            errors=[],
            grant_run_id=document.get("grant_run_id"),
            workspace_id=document.get("workspace_id"),
            lifecycle_stage=document.get("lifecycle_stage"),
        )
    if state.active_revision_plan.get("execution_status") != "completed":
        raise WorkspaceStateError(
            "revision -> critique re-review 要求当前 active RevisionPlan.execution_status=completed。",
            errors=[],
            grant_run_id=document.get("grant_run_id"),
            workspace_id=document.get("workspace_id"),
            lifecycle_stage=document.get("lifecycle_stage"),
        )
    if state.active_draft.get("status") != "revised":
        raise WorkspaceStateError(
            "revision -> critique re-review 要求当前 active draft.status=revised。",
            errors=[],
            grant_run_id=document.get("grant_run_id"),
            workspace_id=document.get("workspace_id"),
            lifecycle_stage=document.get("lifecycle_stage"),
        )
    return "post_revision_rereview"


def _build_critique_context(
    *,
    document: dict[str, Any],
    state: Any,
) -> dict[str, Any]:
    lifecycle_stage = str(document.get("lifecycle_stage") or "").strip()
    entry_mode = _resolve_critique_entry_mode(document=document, state=state)

    existing_critique_ids = [
        item.get("critique_id")
        for item in document.get("mentor_critiques", [])
        if isinstance(item, dict) and isinstance(item.get("critique_id"), str)
    ]
    existing_revision_plan_ids = [
        item.get("revision_plan_id")
        for item in document.get("revision_plans", [])
        if isinstance(item, dict) and isinstance(item.get("revision_plan_id"), str)
    ]
    section_keys = [
        section.get("section_key")
        for section in state.active_draft.get("sections", [])
        if isinstance(section, dict) and isinstance(section.get("section_key"), str)
    ]
    known_ids = sorted(_collect_known_ids(document))
    return {
        "document": document,
        "lifecycle_stage": lifecycle_stage,
        "entry_mode": entry_mode,
        "grant_run_id": document["grant_run_id"],
        "workspace_id": document["workspace_id"],
        "draft_id": state.active_draft["draft_id"],
        "draft_version_label": state.active_draft["version_label"],
        "selected_question": state.selected_question,
        "active_argument_chain": state.active_argument_chain,
        "active_fit_mapping": state.active_fit_mapping,
        "active_draft": state.active_draft,
        "active_revision_plan": state.active_revision_plan,
        "active_critique": state.active_critique,
        "existing_critique_ids": existing_critique_ids,
        "existing_revision_plan_ids": existing_revision_plan_ids,
        "section_keys": section_keys,
        "known_ids": known_ids,
        "next_critique_id": _next_versioned_id("critique", existing_critique_ids),
        "next_revision_plan_id": _next_versioned_id("revision", existing_revision_plan_ids),
    }


def _build_critique_prompt(*, context: dict[str, Any], input_path: str | Path) -> str:
    input_file = Path(input_path).expanduser().resolve()
    mentor_schema = (SchemaStore().root / "mentor-critique.schema.json").resolve()
    revision_schema = (SchemaStore().root / "revision-plan.schema.json").resolve()
    critique_policy = resolve_critique_policy_from_document(_require_object(context, "document"))
    policy_lines = build_policy_prompt_lines(critique_policy)
    reviewed_revision_id = None
    if isinstance(context["active_revision_plan"], dict) and context.get("entry_mode") == "post_revision_rereview":
        reviewed_revision_id = context["active_revision_plan"]["revision_plan_id"]

    return "\n".join(
        [
            "You are executing the MedAutoGrant critique pass.",
            "Read the workspace JSON and the two schema files from disk before you answer.",
            "Do not modify any files. Return JSON only, with no markdown fences.",
            "",
            f"Workspace file: {input_file}",
            f"MentorCritique schema: {mentor_schema}",
            f"RevisionPlan schema: {revision_schema}",
            "",
            "Output contract:",
            (
                'Return exactly one JSON object shaped as '
                '{"surface_kind":"domain_stage_closeout_packet",'
                '"route_id":"critique","domain_output_kind":"mag_critique_output",'
                '"domain_output":{...}}.'
            ),
            'domain_output must contain exactly the keys "mentor_critique" and "revision_plan".',
            "",
            "Critique policy/persona contract:",
            *policy_lines,
            "",
            "Hard constraints:",
            f"- lifecycle stage entering critique pass: {context['lifecycle_stage']}",
            f"- draft_id must be {context['draft_id']}",
            f"- next critique_id should be {context['next_critique_id']}",
            f"- next revision_plan_id should be {context['next_revision_plan_id']}",
            f"- current scientific question must stay exactly: {context['selected_question']['core_question']}",
            f"- current draft version_label is {context['draft_version_label']}",
            f"- allowed draft section keys: {json.dumps(context['section_keys'], ensure_ascii=False)}",
            f"- known object ids for required_input_ids / linked_object_ids: {json.dumps(context['known_ids'], ensure_ascii=False)}",
            "- choose repair actions and scope from the actual diagnosis; cross-section restructuring and upstream route-back are allowed when the argument cannot be repaired locally",
            "- target_ref and required_input_ids must make every proposed repair traceable to the affected artifact and known evidence",
            "- every planned repair needs a directly applicable mutation_payload; choose section scope or whole-draft sections scope from the diagnosis and attached schema",
            "- provide a judgment in each MentorCritique criterion required by the schema; weight and score are optional diagnostics",
            "- do not invent comparison_summary for a planned revision plan",
            "- set revision_plan.execution_status to planned",
            "- revision_plan.pre_revision_version_label must equal the current draft version_label",
            "- revision_plan.post_revision_version_label must be a new non-empty version label different from the current one",
            (
                f"- mentor_critique.reviewed_revision_plan_id must be {reviewed_revision_id}"
                if reviewed_revision_id is not None
                else "- omit mentor_critique.reviewed_revision_plan_id for the first critique pass"
            ),
            "",
            "Owner-recorded human feedback for this exact workspace revision:",
            json.dumps(current_review_feedback(input_path, context["document"]), ensure_ascii=False),
            "Treat these notes as author input; independently assess them. They do not approve quality or export.",
            "",
            "Quality goal:",
            "- produce an independent reviewer judgment over the whole proposal, not a weighted checklist traversal",
            "- produce the smallest coherent repair plan; prefer cross-section coherence over a fixed mutation taxonomy",
        ]
    )


def _normalize_mentor_critique(
    *,
    critique_context: dict[str, Any],
    executor_payload: dict[str, Any],
    payload: dict[str, Any],
) -> dict[str, Any]:
    critique = deepcopy(payload)
    metadata = dict(critique.get("metadata") or {})
    critique["critique_id"] = critique_context["next_critique_id"]
    _ = str(executor_payload.get("kind") or "").strip()
    metadata["owner"] = "Codex CLI critique executor"
    metadata["independent_review_evidence"] = _build_independent_review_evidence(
        critique_context=critique_context,
        critique_id=critique["critique_id"],
        executor_payload=executor_payload,
        owner=metadata["owner"],
    )
    critique["metadata"] = metadata
    critique["draft_id"] = critique_context["draft_id"]
    critique["current_scientific_question"] = critique_context["selected_question"]["core_question"]
    if critique_context.get("entry_mode") == "post_revision_rereview":
        critique["reviewed_revision_plan_id"] = critique_context["active_revision_plan"]["revision_plan_id"]
    else:
        critique.pop("reviewed_revision_plan_id", None)
    _validate_schema_payload(
        critique,
        schema_file="mentor-critique.schema.json",
        grant_run_id=critique_context["grant_run_id"],
        workspace_id=critique_context["workspace_id"],
        lifecycle_stage=critique_context["lifecycle_stage"],
    )
    return critique


def _build_independent_review_evidence(
    *,
    critique_context: dict[str, Any],
    critique_id: str,
    executor_payload: dict[str, Any],
    owner: str,
) -> dict[str, Any]:
    review_attempt_ref = f"mentor_critiques::{critique_id}"
    return _framework_build_independent_review_evidence(
        execution_attempt_ref=(
            f"draft_artifact::{critique_context['grant_run_id']}::{critique_context['draft_id']}"
        ),
        review_attempt_ref=review_attempt_ref,
        owner=owner,
        executor_kind=str(executor_payload.get("kind") or "").strip(),
        session_id=executor_payload.get("session_id"),
        fallback_receipt_ref=f"{review_attempt_ref}::metadata.independent_review_evidence",
        fallback_reviewer_agent_ref="codex_cli::critique_executor",
    )


def _normalize_signoff_items(
    *,
    raw_items: Any,
    critique_context: dict[str, Any],
    critique: dict[str, Any],
) -> list[dict[str, Any]]:
    known_ids = set(critique_context["known_ids"])
    normalized: list[dict[str, Any]] = []
    if isinstance(raw_items, list):
        for idx, item in enumerate(raw_items, start=1):
            if not isinstance(item, dict):
                continue
            clean_item = {
                "item_id": str(item.get("item_id") or f"{critique['critique_id']}-signoff-{idx}").strip(),
                "priority": item.get("priority") if item.get("priority") in {"p0", "p1", "p2"} else "p2",
                "action_type": str(item.get("action_type") or "verify_presubmission_freeze").strip(),
                "target_ref": str(item.get("target_ref") or f"draft:{critique_context['draft_id']}").strip(),
                "action": str(item.get("action") or "核验送审前冻结清单与证据回指完整性。").strip(),
                "done_criteria": str(item.get("done_criteria") or "草稿与证据链完整且满足 ready_for_submission 冻结条件。").strip(),
                "required_input_ids": [
                    ref_id
                    for ref_id in (item.get("required_input_ids") or [])
                    if isinstance(ref_id, str) and ref_id in known_ids
                ],
            }
            normalized.append(clean_item)
    if not normalized:
        normalized.append(
            {
                "item_id": f"{critique['critique_id']}-signoff-1",
                "priority": "p2",
                "action_type": "verify_presubmission_freeze",
                "target_ref": f"draft:{critique_context['draft_id']}",
                "action": "确认当前版本已满足送审前冻结条件，无需新增文本改写。",
                "done_criteria": "进入 presubmission freeze 并锁定最终送审基线。",
                "required_input_ids": [],
            }
        )
    return normalized


def _normalize_revision_plan(
    *,
    critique_context: dict[str, Any],
    critique: dict[str, Any],
    payload: dict[str, Any],
) -> dict[str, Any]:
    revision_plan = deepcopy(payload)
    revision_plan["revision_plan_id"] = critique_context["next_revision_plan_id"]
    revision_plan["draft_id"] = critique_context["draft_id"]
    revision_plan["critique_id"] = critique["critique_id"]

    if critique.get("verdict") == "ready_for_submission":
        revision_plan["items"] = _normalize_signoff_items(
            raw_items=revision_plan.get("items"),
            critique_context=critique_context,
            critique=critique,
        )
        revision_plan["execution_status"] = "planned"
        revision_plan["pre_revision_version_label"] = critique_context["draft_version_label"]
        post_label = revision_plan.get("post_revision_version_label")
        if (
            not isinstance(post_label, str)
            or not post_label.strip()
            or post_label == critique_context["draft_version_label"]
        ):
            revision_plan["post_revision_version_label"] = f"{critique_context['draft_version_label']}-frozen"
        revision_plan.pop("comparison_summary", None)
        _validate_schema_payload(
            revision_plan,
            schema_file="revision-plan.schema.json",
            grant_run_id=critique_context["grant_run_id"],
            workspace_id=critique_context["workspace_id"],
            lifecycle_stage=critique_context["lifecycle_stage"],
        )
        return revision_plan

    revision_plan["execution_status"] = "planned"
    revision_plan["pre_revision_version_label"] = critique_context["draft_version_label"]
    revision_plan.pop("comparison_summary", None)
    post_revision_version_label = revision_plan.get("post_revision_version_label")
    if (
        not isinstance(post_revision_version_label, str)
        or not post_revision_version_label.strip()
        or post_revision_version_label == critique_context["draft_version_label"]
    ):
        raise WorkspaceStateError(
            "critique pass 生成的 post_revision_version_label 必须为新的非空版本号。",
            errors=[],
            grant_run_id=critique_context["grant_run_id"],
            workspace_id=critique_context["workspace_id"],
            lifecycle_stage=critique_context["lifecycle_stage"],
        )
    items = revision_plan.get("items")
    if not isinstance(items, list) or not items:
        raise WorkspaceStateError(
            "critique pass 生成的 RevisionPlan.items 必须为非空列表。",
            errors=[],
            grant_run_id=critique_context["grant_run_id"],
            workspace_id=critique_context["workspace_id"],
            lifecycle_stage=critique_context["lifecycle_stage"],
        )
    for item in items:
        _validate_revision_item(
            item,
            section_keys=set(critique_context["section_keys"]),
            known_ids=set(critique_context["known_ids"]),
            grant_run_id=critique_context["grant_run_id"],
            workspace_id=critique_context["workspace_id"],
            lifecycle_stage=critique_context["lifecycle_stage"],
        )
    _validate_schema_payload(
        revision_plan,
        schema_file="revision-plan.schema.json",
        grant_run_id=critique_context["grant_run_id"],
        workspace_id=critique_context["workspace_id"],
        lifecycle_stage=critique_context["lifecycle_stage"],
    )
    return revision_plan


def _validate_schema_payload(
    payload: dict[str, Any],
    *,
    schema_file: str,
    grant_run_id: str,
    workspace_id: str,
    lifecycle_stage: str,
) -> None:
    validate_contract_schema(
        payload,
        schema_file=schema_file,
        context=schema_file,
        grant_run_id=grant_run_id,
        workspace_id=workspace_id,
        lifecycle_stage=lifecycle_stage,
    )


def _validate_revision_item(
    item: Any,
    *,
    section_keys: set[str],
    known_ids: set[str],
    grant_run_id: str,
    workspace_id: str,
    lifecycle_stage: str,
) -> None:
    if not isinstance(item, dict):
        raise WorkspaceStateError(
            "critique pass 生成的 RevisionPlan.items[] 必须都是 object。",
            errors=[],
            grant_run_id=grant_run_id,
            workspace_id=workspace_id,
            lifecycle_stage=lifecycle_stage,
        )
    action_type = item.get("action_type")
    if not isinstance(action_type, str) or not action_type.strip():
        raise WorkspaceStateError(
            "critique pass 的 revision item.action_type 必须为非空专业修订标签。",
            errors=[],
            grant_run_id=grant_run_id,
            workspace_id=workspace_id,
            lifecycle_stage=lifecycle_stage,
        )
    target_ref = item.get("target_ref")
    if not isinstance(target_ref, str) or not target_ref.strip():
        raise WorkspaceStateError(
            "critique pass 的 revision item.target_ref 必须为非空 artifact ref。",
            errors=[],
            grant_run_id=grant_run_id,
            workspace_id=workspace_id,
            lifecycle_stage=lifecycle_stage,
        )
    mutation_payload = item.get("mutation_payload")
    if not isinstance(mutation_payload, dict):
        raise WorkspaceStateError(
            "critique pass 的 revision item 必须包含 mutation_payload。",
            errors=[],
            grant_run_id=grant_run_id,
            workspace_id=workspace_id,
            lifecycle_stage=lifecycle_stage,
        )
    operation = mutation_payload.get("operation")
    if operation not in EXECUTABLE_REVISION_OPERATIONS:
        raise WorkspaceStateError(
            f"critique pass 的 mutation_payload.operation 必须属于 {EXECUTABLE_REVISION_OPERATIONS}。",
            errors=[],
            grant_run_id=grant_run_id,
            workspace_id=workspace_id,
            lifecycle_stage=lifecycle_stage,
        )
    if operation == "replace_draft_section":
        if not target_ref.startswith("section:"):
            raise WorkspaceStateError("section repair 的 target_ref 必须形如 section:<section_key>。")
        section_key = target_ref.split(":", 1)[1]
        if section_key not in section_keys:
            raise WorkspaceStateError(f"critique pass 不能把 revision item 指向不存在的 section: {section_key}")
        if mutation_payload.get("target_section_key") != section_key:
            raise WorkspaceStateError("mutation_payload.target_section_key 必须与 section target_ref 一致。")
        if not isinstance(mutation_payload.get("replacement_text"), str) or not mutation_payload["replacement_text"].strip():
            raise WorkspaceStateError("section repair 必须提供 replacement_text。")
    else:
        if not target_ref.startswith("draft:"):
            raise WorkspaceStateError("whole-draft repair 的 target_ref 必须形如 draft:<draft_id>。")
        replacement_sections = mutation_payload.get("replacement_sections")
        if not isinstance(replacement_sections, list) or not replacement_sections:
            raise WorkspaceStateError("whole-draft repair 必须提供非空 replacement_sections。")
    linked_object_ids = mutation_payload.get("linked_object_ids")
    required_input_ids = item.get("required_input_ids")
    if not isinstance(linked_object_ids, list) or not isinstance(required_input_ids, list):
        raise WorkspaceStateError(
            "critique pass 的 linked_object_ids / required_input_ids 必须为列表。",
            errors=[],
            grant_run_id=grant_run_id,
            workspace_id=workspace_id,
            lifecycle_stage=lifecycle_stage,
        )
    unknown_ids = [
        ref_id
        for ref_id in linked_object_ids
        if not isinstance(ref_id, str) or not ref_id or ref_id not in known_ids
    ]
    if unknown_ids:
        raise WorkspaceStateError(
            f"critique pass 的 linked_object_ids 引用了未知对象: {unknown_ids}",
            errors=[],
            grant_run_id=grant_run_id,
            workspace_id=workspace_id,
            lifecycle_stage=lifecycle_stage,
        )
    missing_required_inputs = [
        ref_id for ref_id in required_input_ids if ref_id not in linked_object_ids
    ]
    if missing_required_inputs:
        raise WorkspaceStateError(
            "critique pass 的 linked_object_ids 必须覆盖 required_input_ids。",
            errors=[],
            grant_run_id=grant_run_id,
            workspace_id=workspace_id,
            lifecycle_stage=lifecycle_stage,
        )


def _require_object(payload: dict[str, Any], key: str) -> dict[str, Any]:
    value = payload.get(key)
    if not isinstance(value, dict):
        raise WorkspaceStateError(f"critique executor 输出缺少 object 字段: {key}")
    return value


def _next_versioned_id(prefix: str, existing_ids: list[str]) -> str:
    pattern = re.compile(rf"^{re.escape(prefix)}-v(\d+)$")
    max_index = 0
    for value in existing_ids:
        match = pattern.match(value)
        if match:
            max_index = max(max_index, int(match.group(1)))
    return f"{prefix}-v{max_index + 1}"
