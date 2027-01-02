"""Shared deterministic helpers for Med Auto Grant authoring, critique, and revision executors."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import Any

from med_autogrant.domain_runtime.contracts import validate_contract_schema
from med_autogrant.workspace_types import WorkspaceStateError

EXECUTABLE_REVISION_OPERATIONS = ("replace_draft_section", "replace_draft_sections")


def existing_ids(
    document: Mapping[str, Any],
    collection_key: str,
    id_key: str,
) -> list[str]:
    """Collect string IDs from a workspace object list."""
    return [
        item[id_key]
        for item in document.get(collection_key, [])
        if isinstance(item, dict) and isinstance(item.get(id_key), str)
    ]


def next_versioned_id(prefix: str, existing: list[str]) -> str:
    """Return the next `<prefix>-v<N>` identifier greater than any existing match."""
    pattern = re.compile(rf"^{re.escape(prefix)}-v(\d+)$")
    max_index = 0
    for value in existing:
        match = pattern.match(value)
        if match:
            max_index = max(max_index, int(match.group(1)))
    return f"{prefix}-v{max_index + 1}"


def validate_workspace_or_raise(
    document: dict[str, Any],
    *,
    validate_fn: Callable[[dict[str, Any]], Any] | None = None,
) -> None:
    """Validate a workspace document and raise WorkspaceStateError on the first issue."""
    if validate_fn is None:
        from med_autogrant.workspace_validation import validate_workspace_document

        validate_fn = validate_workspace_document
    validation = validate_fn(document)
    if validation.ok:
        return
    first_issue = validation.errors[0]
    raise WorkspaceStateError(
        f"{first_issue.path}: {first_issue.message}",
        errors=validation.errors,
        grant_run_id=document.get("grant_run_id"),
        workspace_id=document.get("workspace_id"),
        lifecycle_stage=document.get("lifecycle_stage"),
    )


def validate_schema_payload(
    payload: dict[str, Any],
    *,
    schema_file: str,
    grant_run_id: str,
    workspace_id: str,
    lifecycle_stage: str,
    validate_fn: Callable[..., None] | None = None,
) -> None:
    """Validate one executor payload object against its JSON Schema contract."""
    validator = validate_fn or validate_contract_schema
    validator(
        payload,
        schema_file=schema_file,
        context=schema_file,
        grant_run_id=grant_run_id,
        workspace_id=workspace_id,
        lifecycle_stage=lifecycle_stage,
    )


def _state_error(
    message: str,
    *,
    include_context: bool,
    grant_run_id: str | None,
    workspace_id: str | None,
    lifecycle_stage: str | None,
) -> WorkspaceStateError:
    if not include_context:
        return WorkspaceStateError(message)
    return WorkspaceStateError(
        message,
        errors=[],
        grant_run_id=grant_run_id,
        workspace_id=workspace_id,
        lifecycle_stage=lifecycle_stage,
    )


def validate_revision_item_contract(
    item: Any,
    *,
    section_keys: set[str],
    known_ids: set[str],
    grant_run_id: str | None = None,
    workspace_id: str | None = None,
    lifecycle_stage: str | None = None,
    enforce_execution_invariants: bool = False,
    seen_section_keys: set[str] | None = None,
    outline_index: Mapping[str, Any] | None = None,
    item_count: int = 1,
) -> str | None:
    """Validate one RevisionPlan item mutation contract.

    Returns the target section key for ``replace_draft_section`` or ``None`` for
    ``replace_draft_sections``.
    """
    exec_mode = enforce_execution_invariants
    prefix = f"item {item.get('item_id')} 的 " if (exec_mode and isinstance(item, dict)) else "critique pass "

    def fail(msg: str, *, with_ctx: bool = not exec_mode) -> WorkspaceStateError:
        return _state_error(
            msg,
            include_context=with_ctx,
            grant_run_id=grant_run_id,
            workspace_id=workspace_id,
            lifecycle_stage=lifecycle_stage,
        )

    if not isinstance(item, dict):
        raise fail(
            "RevisionPlan.items[] 中存在非 object item，无法执行 deterministic mutation。"
            if exec_mode
            else "critique pass 生成的 RevisionPlan.items[] 必须都是 object。"
        )

    for field, label in (("action_type", "非空专业修订标签"), ("target_ref", "非空 artifact ref")):
        value = item.get(field)
        if not isinstance(value, str) or not value.strip():
            raise fail(
                f"{prefix}{field} 必须为{label}。"
                if exec_mode
                else f"critique pass 的 revision item.{field} 必须为{label}。"
            )
    target_ref = item["target_ref"]

    mutation_payload = item.get("mutation_payload")
    if not isinstance(mutation_payload, dict):
        raise fail(
            f"{prefix}缺少 mutation_payload，无法执行 deterministic mutation。"
            if exec_mode
            else "critique pass 的 revision item 必须包含 mutation_payload。"
        )

    operation = mutation_payload.get("operation")
    if operation not in EXECUTABLE_REVISION_OPERATIONS:
        allowed = sorted(EXECUTABLE_REVISION_OPERATIONS) if exec_mode else EXECUTABLE_REVISION_OPERATIONS
        raise fail(f"{prefix}{'mutation_payload.operation' if exec_mode else '的 mutation_payload.operation'} 必须属于 {allowed}。")

    if operation == "replace_draft_sections":
        label = "replace_draft_sections" if exec_mode else "whole-draft repair"
        if not target_ref.startswith("draft:"):
            raise WorkspaceStateError(f"{label} 的 target_ref 必须形如 draft:<draft_id>。")
        replacement_sections = mutation_payload.get("replacement_sections")
        if not isinstance(replacement_sections, list) or not replacement_sections:
            raise WorkspaceStateError(f"{label} 必须提供非空 replacement_sections。")
        if exec_mode:
            if item_count != 1:
                raise WorkspaceStateError("whole-draft repair 必须作为唯一 mutation item，避免与局部替换产生顺序歧义。")
            for replacement in replacement_sections:
                if not isinstance(replacement, dict):
                    raise WorkspaceStateError("replacement_sections 必须是 object 列表。")
                for field in ("section_key", "section_title", "text"):
                    if not isinstance(replacement.get(field), str) or not replacement[field].strip():
                        raise WorkspaceStateError(f"replacement_sections.{field} 必须为非空字符串。")
                replacement_ids = replacement.get("linked_object_ids")
                if not isinstance(replacement_ids, list) or any(ref_id not in known_ids for ref_id in replacement_ids):
                    raise WorkspaceStateError("replacement_sections.linked_object_ids 必须只引用已知对象。")
        return None

    if not target_ref.startswith("section:"):
        raise WorkspaceStateError(
            f"{prefix}target_ref 必须形如 section:<section_key>。"
            if exec_mode
            else "section repair 的 target_ref 必须形如 section:<section_key>。"
        )
    target_section_key = target_ref.split(":", 1)[1]
    if not target_section_key or target_section_key not in section_keys:
        raise WorkspaceStateError(
            f"target section 不存在: {target_section_key}。"
            if exec_mode
            else f"critique pass 不能把 revision item 指向不存在的 section: {target_section_key}"
        )
    if seen_section_keys is not None and target_section_key in seen_section_keys:
        raise WorkspaceStateError(f"发现 duplicate target section: {target_section_key}。")
    if mutation_payload.get("target_section_key") != target_section_key:
        raise WorkspaceStateError(
            f"{prefix}target_ref 与 mutation_payload.target_section_key 必须一致。"
            if exec_mode
            else "mutation_payload.target_section_key 必须与 section target_ref 一致。"
        )
    replacement_text = mutation_payload.get("replacement_text")
    if not isinstance(replacement_text, str) or not replacement_text.strip():
        raise WorkspaceStateError(
            f"{prefix}mutation_payload.replacement_text 必须为非空字符串。"
            if exec_mode
            else "section repair 必须提供 replacement_text。"
        )

    linked_object_ids = mutation_payload.get("linked_object_ids")
    required_input_ids = item.get("required_input_ids")
    if exec_mode:
        if (
            not isinstance(linked_object_ids, list)
            or not linked_object_ids
            or any(not isinstance(ref_id, str) or not ref_id for ref_id in linked_object_ids)
        ):
            raise WorkspaceStateError(f"{prefix}mutation_payload.linked_object_ids 必须为非空字符串列表。")
        if not isinstance(required_input_ids, list):
            raise WorkspaceStateError(f"{prefix}required_input_ids 必须为 list。")
    elif not isinstance(linked_object_ids, list) or not isinstance(required_input_ids, list):
        raise fail("critique pass 的 linked_object_ids / required_input_ids 必须为列表。")

    unknown_ids = [
        ref_id for ref_id in linked_object_ids if not isinstance(ref_id, str) or not ref_id or ref_id not in known_ids
    ]
    if unknown_ids:
        raise fail(
            f"{prefix}linked_object_ids 引用了不存在的对象: {unknown_ids}。"
            if exec_mode
            else f"critique pass 的 linked_object_ids 引用了未知对象: {unknown_ids}"
        )
    if any(ref_id not in linked_object_ids for ref_id in required_input_ids):
        raise fail(
            f"{prefix}mutation_payload.linked_object_ids 必须覆盖 required_input_ids。"
            if exec_mode
            else "critique pass 的 linked_object_ids 必须覆盖 required_input_ids。"
        )
    if exec_mode and outline_index is not None and target_section_key in outline_index:
        replacement_core_claim = mutation_payload.get("replacement_core_claim")
        if not isinstance(replacement_core_claim, str) or not replacement_core_claim.strip():
            raise WorkspaceStateError(
                f"{prefix}target section 已存在 outline 条目，因此 mutation_payload.replacement_core_claim 必填。"
            )

    if seen_section_keys is not None:
        seen_section_keys.add(target_section_key)
    return target_section_key
