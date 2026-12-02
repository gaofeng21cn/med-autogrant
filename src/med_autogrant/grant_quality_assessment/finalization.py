from __future__ import annotations

from typing import Any

from med_autogrant.grant_quality_support.primitives import _dedupe_preserve_order

from . import REVIEW_CONTEXT_STAGES, QualityContext, _QUALITY_DIMENSION_SPECS
from .issue_lineage import _build_issue


def _finalize_dimension(
    *,
    dimension_id: str,
    summary: str,
    score: int,
    blockers: list[str],
    evidence_gaps: list[str],
    evidence_refs: list[str] | None = None,
    context: QualityContext,
) -> dict[str, Any]:
    spec = next(item for item in _QUALITY_DIMENSION_SPECS if item["dimension_id"] == dimension_id)
    resolved_blockers = _dedupe_preserve_order(blockers)
    resolved_gaps = _dedupe_preserve_order(evidence_gaps)
    resolved_refs = _dedupe_preserve_order(evidence_refs or [])
    status = _resolve_dimension_status(
        blockers=resolved_blockers,
        evidence_gaps=resolved_gaps,
    )
    tracked_issues = [
        _build_issue(
            dimension_id=dimension_id,
            summary=item,
            severity="hard",
            source_surface=dimension_id,
            rollback_stage=spec["rollback_stage"],
            evidence_refs=resolved_refs,
            context=context,
        )
        for item in resolved_blockers
    ]
    tracked_issues.extend(
        _build_issue(
            dimension_id=dimension_id,
            summary=item,
            severity="gap",
            source_surface=dimension_id,
            rollback_stage=None,
            evidence_refs=resolved_refs,
            context=context,
        )
        for item in resolved_gaps
        if item not in resolved_blockers
    )
    return {
        "dimension_id": dimension_id,
        "label": spec["label"],
        "status": status,
        "score": max(0, min(int(score), 100)),
        "summary": summary,
        "blocking_issues": resolved_blockers,
        "evidence_gaps": resolved_gaps,
        "evidence_refs": resolved_refs,
        "rollback_stage": spec["rollback_stage"] if resolved_blockers else None,
        "tracked_issues": tracked_issues,
    }


def _resolve_dimension_status(*, blockers: list[str], evidence_gaps: list[str]) -> str:
    if blockers:
        return "blocked"
    return "watch" if evidence_gaps else "no_findings"


def _resolve_overall_status(
    *,
    lifecycle_stage: str,
    critique_summary: dict[str, Any] | None,
    required_input_gaps: list[str],
    unresolved_hard_issues: list[str],
    ai_reviewer_required: bool,
) -> str:
    if required_input_gaps:
        return "blocked"
    if ai_reviewer_required or critique_summary is None:
        return "review_pending"
    if (
        critique_summary["verdict"] == "ready_for_submission"
        and not critique_summary.get("forced_rollback_stage")
        and not unresolved_hard_issues
    ):
        return "submission_grade_candidate" if lifecycle_stage == "frozen" else "near_submission_candidate"
    return "in_review"


def _build_loop_gate(
    *,
    lifecycle_stage: str,
    overall_status: str,
    blocked_dimensions: list[dict[str, Any]],
    unresolved_hard_issues: list[str],
    ai_reviewer_required: bool = False,
) -> dict[str, Any]:
    if ai_reviewer_required:
        return {
            "action": "continue",
            "recommended_stage": "critique",
            "reason": "An independent AI critique is needed to assess submission readiness.",
        }
    if blocked_dimensions:
        blocker = blocked_dimensions[0]
        recommended_stage = blocker.get("rollback_stage") or "revision"
        reason = blocker["blocking_issues"][0]
        return {
            "action": "route_back_recommended",
            "recommended_stage": recommended_stage,
            "reason": reason,
        }
    if overall_status == "submission_grade_candidate":
        return {
            "action": "ready_for_submission",
            "recommended_stage": None,
            "reason": "独立 AI 评审确认当前冻结版本可进入送审。",
        }
    if overall_status == "near_submission_candidate":
        return {
            "action": "continue",
            "recommended_stage": "frozen",
            "reason": "独立 AI 评审建议进入送审前冻结。",
        }
    recommended_stage = "revision" if lifecycle_stage in REVIEW_CONTEXT_STAGES else lifecycle_stage
    reason = "继续评审和修订当前版本。"
    if unresolved_hard_issues:
        reason = unresolved_hard_issues[0]
    return {
        "action": "continue",
        "recommended_stage": recommended_stage,
        "reason": reason,
    }


def _build_scorecard_summary(
    *,
    overall_status: str,
    blocked_dimensions: list[dict[str, Any]],
) -> str:
    if blocked_dimensions:
        blocker = blocked_dimensions[0]
        return f"当前有待处理的必需输入或评审问题。{blocker['blocking_issues'][0]}"
    if overall_status == "review_pending":
        return "当前版本等待独立 AI 评审。"
    if overall_status == "submission_grade_candidate":
        return "独立 AI 评审确认当前冻结版本可进入送审。"
    if overall_status == "near_submission_candidate":
        return "独立 AI 评审建议进入送审前冻结。"
    return "当前版本仍在评审与修订流程中。"


def _resolve_quality_progression(
    *,
    closed_issue_ids: list[str],
    new_issue_ids: list[str],
) -> str:
    if new_issue_ids:
        return "mixed" if closed_issue_ids else "regressed"
    if closed_issue_ids:
        return "improved"
    return "stable"
