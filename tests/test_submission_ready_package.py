from __future__ import annotations

from copy import deepcopy
import json
import tempfile
import unittest
from pathlib import Path

from support.cli import run_cli, run_json_cli  # noqa: E402


REPO_ROOT = Path(__file__).resolve().parents[1]
FROZEN = REPO_ROOT / "examples" / "nsfc_workspace_p3c_presubmission_frozen.json"
EXPORT_VERDICT = {
    "export_verdict_ref": "mag-verdict://submission-ready-export/nsfc-demo-001/draft-v1",
    "verdict_state": "submission_ready",
    "owner": "med-autogrant",
    "source_kind": "mag_owner_receipt",
    "provenance_ref": "runtime://mag/receipts/export/nsfc-demo-001/draft-v1.json",
}


class SubmissionReadyPackageTest(unittest.TestCase):
    def test_complete_package_is_a_review_pending_candidate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            workspace_path = self._complete_workspace(tmp_root, include_export_verdict=True)
            output_dir = tmp_root / "submission-ready"
            payload = run_json_cli(
                "package", "submission-ready", "--input", str(workspace_path), "--output-dir", str(output_dir), "--format", "json"
            )

            paths = {name: Path(path) for name, path in payload["output_paths"].items()}
            self.assertEqual(set(paths), {"artifact_bundle", "final_package", "hosted_contract_bundle", "submission_ready_package"})
            self.assertTrue(all(path.exists() for path in paths.values()))
            self.assertEqual(json.loads(paths["artifact_bundle"].read_text(encoding="utf-8"))["bundle_kind"], "artifact_bundle")
            final_package = json.loads(paths["final_package"].read_text(encoding="utf-8"))
            self.assertEqual(final_package["package_kind"], "final_package")
            self.assertEqual(final_package["checkpoint_summary"]["checkpoint_status"], "submission_frozen")
            self.assertEqual(json.loads(paths["hosted_contract_bundle"].read_text(encoding="utf-8"))["bundle_kind"], "hosted_contract_bundle")

            package = payload["submission_ready_package"]
            self.assertEqual(package["package_kind"], "submission_ready_package")
            self.assertEqual(package["readiness_verdict"], "candidate_ready_for_review")
            self.assertFalse(package["submission_ready"])
            self.assertFalse(package["fully_automatic"])
            self.assertFalse(package["external_submission_performed"])
            self.assertEqual(package["handoff_review"], {
                "status": "pending_fresh_review",
                "exact_artifact_hashes_required": True,
                "ready_claim_authorized": False,
                "decisive_attempt_roles": ["reviewer", "re_reviewer"],
                "review_receipt_surface_kind": "opl_stage_review_receipt",
                "review_receipt_materializer": "opl_stage_run_controller",
                "local_readiness_authority_owner": "med-autogrant",
                "local_readiness_requirement_mode": "all_of",
                "local_readiness_contract_ref": (
                    "contracts/owner_receipt_contract.json"
                    "#/local_submission_ready_projection_contract"
                ),
                "local_readiness_required_ref_kinds": [
                    "opl_stage_review_receipt",
                    "submission_ready_export_verdict",
                ],
                "epistemic_review_scope_profile_ref": (
                    "contracts/epistemic_review_scope_profile.json"
                ),
                "required_current_epistemic_scope_ids": [
                    "mag:package_and_submit_ready:grant_content",
                    "mag:package_and_submit_ready:grant_methodology",
                    "mag:package_and_submit_ready:grant_reference",
                    "mag:package_and_submit_ready:grant_display",
                    "mag:package_and_submit_ready:grant_export",
                    "mag:package_and_submit_ready:grant_package",
                ],
                "reviewed_artifact_hashes_role": (
                    "transport_identity_locator_and_stale_hint_only"
                ),
                "hash_change_alone_invalidates_epistemic_review": False,
                "release_integrity_contract_ref": (
                    "contracts/epistemic_review_scope_profile.json#/release_integrity"
                ),
                "release_integrity_separate": True,
            })
            self.assertEqual(package["submission_ready_export_verdict"], EXPORT_VERDICT)
            self.assertEqual(package["mechanical_package_completeness"]["status"], "passed")
            self.assertEqual(package["audit_summary"]["blocking_issue_count"], 0)
            self.assertEqual(payload["status"], "completed")
            self.assertFalse(payload["terminal_ready_claim_authorized"])
            self.assertEqual(payload["next_quality_attempt_role"], "reviewer")
            self.assertIn("## 研究方案", package["submission_dossier"]["final_draft_markdown"])
            self.assertEqual(json.loads(paths["submission_ready_package"].read_text(encoding="utf-8")), package)

    def test_incomplete_materials_record_quality_debt_without_submission_ready_claim(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            output_dir = tmp_root / "submission-ready"
            payload = run_json_cli(
                "package",
                "submission-ready",
                "--input",
                str(self._workspace_with_export_verdict(tmp_root)),
                "--output-dir",
                str(output_dir),
                "--format",
                "json",
            )
            package = payload["submission_ready_package"]
            issue_ids = {issue["issue_id"] for issue in package["blocking_issues"]}

            self.assertFalse(package["submission_ready"])
            self.assertEqual(package["readiness_verdict"], "candidate_blocked")
            self.assertFalse(package["handoff_review"]["ready_claim_authorized"])
            self.assertIn("missing_mandatory_sections", issue_ids)
            self.assertEqual(
                payload["quality_debt"]["semantic_route_owner"],
                "decisive_codex_attempt",
            )
            self.assertTrue(output_dir.exists())

    def test_text_output_cannot_present_producer_package_as_submission_ready(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            exit_code, stdout, stderr = run_cli(
                "package",
                "submission-ready",
                "--input",
                str(self._complete_workspace(tmp_root, include_export_verdict=True)),
                "--output-dir",
                str(tmp_root / "submission-ready"),
                "--format",
                "text",
            )

            self.assertEqual(exit_code, 0)
            self.assertEqual(stderr, "")
            self.assertIn("readiness_verdict: candidate_ready_for_review", stdout)
            self.assertIn("handoff_review_status: pending_fresh_review", stdout)
            self.assertIn("submission_ready: false", stdout)

    def test_missing_owner_export_verdict_fails_closed_before_writing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            output_dir = tmp_root / "submission-ready"
            exit_code, stdout, stderr = run_cli(
                "package",
                "submission-ready",
                "--input",
                str(self._complete_workspace(tmp_root, include_export_verdict=False)),
                "--output-dir",
                str(output_dir),
                "--format",
                "json",
            )

            self.assertEqual(exit_code, 1)
            self.assertEqual(stderr, "")
            self.assertIn(
                "submission_ready_export_verdict: must be one of: object",
                json.loads(stdout)["error"],
            )
            self.assertFalse(output_dir.exists())

    def test_non_mag_export_verdict_cannot_authorize_local_readiness(self) -> None:
        from med_autogrant.submission_ready import (
            SubmissionReadyExportVerdictError,
            normalize_submission_ready_export_verdict,
        )

        with self.assertRaisesRegex(SubmissionReadyExportVerdictError, "owner must be med-autogrant"):
            normalize_submission_ready_export_verdict(
                {
                    "export_verdict_ref": "reviewer://export-verdict",
                    "verdict_state": "submission_ready",
                    "owner": "Codex CLI critique executor",
                    "source_kind": "ai_backed_export_receipt",
                    "provenance_ref": "runtime://reviewer/export-verdict.json",
                }
            )

    def test_typed_blocker_cannot_claim_submission_ready(self) -> None:
        from med_autogrant.submission_ready import (
            SubmissionReadyExportVerdictError,
            normalize_submission_ready_export_verdict,
        )

        with self.assertRaisesRegex(SubmissionReadyExportVerdictError, "requires verdict_state=blocked"):
            normalize_submission_ready_export_verdict(
                {
                    "export_verdict_ref": "mag-blocker://submission-ready/export",
                    "verdict_state": "submission_ready",
                    "owner": "med-autogrant",
                    "source_kind": "mag_owner_typed_blocker",
                    "provenance_ref": "runtime://mag/blockers/export.json",
                }
            )

    def test_recover_interrupted_promotion(self) -> None:
        import subprocess
        import sys
        from med_autogrant.domain_runtime import package_surface as delivery

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pending = root / ".delivery.pending"
            targets = [root / name for name in ["a.json", "b.json", "c.json", "d.json"]]
            for dest in targets:
                dest.write_text("previous", encoding="utf8")
            child = subprocess.run([sys.executable, "-c", """
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from med_autogrant.domain_runtime import package_surface as delivery
pending = Path(sys.argv[2])
pairs = {}
for name in sys.argv[3:]:
    target = Path(name)
    staged = target.with_suffix(".staged")
    staged.write_text("next", encoding="utf8")
    pairs[target] = staged
replace = os.replace
def stop_after_first(src, dest):
    replace(src, dest)
    os._exit(73)
os.replace = stop_after_first
delivery._publish_delivery(pending, pairs)
""", str(Path(delivery.__file__).resolve().parents[2]), str(pending), *map(str, targets)])
            self.assertEqual(child.returncode, 73)
            self.assertEqual(targets[0].read_text(), "next")
            delivery._recover_delivery(pending, tuple(targets))
            delivery._recover_delivery(pending, tuple(targets))
            self.assertTrue(all(dest.read_text() == "previous" for dest in targets))

    def test_mid_commit_interruption_rolls_back_all_four_files_without_version_mix(self) -> None:
        import os as _os
        from unittest import mock
        from med_autogrant.domain_runtime.substrate import MagDomainRuntime
        from med_autogrant.workspace_types import WorkspaceFileError

        runtime = MagDomainRuntime()
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            ws_v1 = self._complete_workspace(tmp_root, include_export_verdict=True)
            output_dir = tmp_root / "submission-ready"
            runtime.build_submission_ready_package(input_path=ws_v1, output_dir=output_dir)

            expected_files = [
                output_dir / "artifact-bundle.json",
                output_dir / "final-package.json",
                output_dir / "hosted-contract-bundle.json",
                output_dir / "submission-ready-package.json",
            ]
            v1_snapshot = {p: p.read_bytes() for p in expected_files}

            ws_v2_data = json.loads(ws_v1.read_text(encoding="utf-8"))
            for section in ws_v2_data["application_drafts"][-1]["sections"]:
                if section["section_key"] == "plan":
                    section["text"] = "V2 修订版研究方案：新增空间转录组与配体阻断验证。"
            ws_v2 = tmp_root / "complete-v2.json"
            ws_v2.write_text(json.dumps(ws_v2_data, ensure_ascii=False), encoding="utf-8")

            real_replace = _os.replace
            resolved_out = output_dir.resolve()
            target_names = {p.name for p in expected_files}
            promoted_count = 0

            def flaky_replace(src: str | Path, dst: str | Path) -> None:
                nonlocal promoted_count
                dst_path = Path(dst).resolve()
                if dst_path.parent == resolved_out and dst_path.name in target_names and Path(src).name == dst_path.name:
                    promoted_count += 1
                    if promoted_count == 3:
                        raise OSError("simulated power loss on 3rd package file promotion")
                real_replace(src, dst)

            with mock.patch("med_autogrant.domain_runtime.package_surface.os.replace", side_effect=flaky_replace):
                with self.assertRaises(WorkspaceFileError):
                    runtime.build_submission_ready_package(input_path=ws_v2, output_dir=output_dir)

            self.assertEqual(promoted_count, 3)
            for file_path, prior_bytes in v1_snapshot.items():
                self.assertEqual(file_path.read_bytes(), prior_bytes)
                self.assertNotIn("V2 修订版研究方案", file_path.read_text(encoding="utf-8"))
            leftover_staging = list(tmp_root.resolve().glob(".submission-ready.staging-*"))
            self.assertEqual(leftover_staging, [])

    def test_concurrent_package_builds_serialize_cleanly_without_mixed_files(self) -> None:
        from concurrent.futures import ThreadPoolExecutor
        from med_autogrant.domain_runtime.substrate import MagDomainRuntime

        runtime = MagDomainRuntime()
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            base_ws = json.loads(self._complete_workspace(tmp_root, include_export_verdict=True).read_text(encoding="utf-8"))
            output_dir = tmp_root / "submission-ready"

            variants: list[tuple[str, Path]] = []
            for idx in range(6):
                marker = f"CONCURRENT-MARKER-{idx:02d}"
                doc = deepcopy(base_ws)
                for section in doc["application_drafts"][-1]["sections"]:
                    if section["section_key"] == "plan":
                        section["text"] = f"{marker}：完成通讯轴筛选与阻断验证。"
                ws_path = tmp_root / f"ws-concurrent-{idx}.json"
                ws_path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
                variants.append((marker, ws_path))

            def worker(ws_path: Path) -> None:
                runtime.build_submission_ready_package(input_path=ws_path, output_dir=output_dir)

            with ThreadPoolExecutor(max_workers=4) as pool:
                futures = [pool.submit(worker, ws_path) for _, ws_path in variants]
                for fut in futures:
                    fut.result()

            artifact_text = (output_dir / "artifact-bundle.json").read_text(encoding="utf-8")
            final_text = (output_dir / "final-package.json").read_text(encoding="utf-8")
            sub_text = (output_dir / "submission-ready-package.json").read_text(encoding="utf-8")
            hosted_pkg = json.loads((output_dir / "hosted-contract-bundle.json").read_text(encoding="utf-8"))

            final_markers = [m for m, _ in variants if m in final_text]
            sub_markers = [m for m, _ in variants if m in sub_text]
            artifact_markers = [m for m, _ in variants if m in artifact_text]
            self.assertEqual(len(final_markers), 1)
            self.assertEqual(final_markers, sub_markers)
            if artifact_markers:
                self.assertEqual(artifact_markers, final_markers)
            self.assertEqual(hosted_pkg["bundle_kind"], "hosted_contract_bundle")
            self.assertEqual(list(tmp_root.resolve().glob(".submission-ready.staging-*")), [])

    def test_wrong_draft_identity_refuses_overwrite_without_touching_existing_package(self) -> None:
        from med_autogrant.domain_runtime.substrate import MagDomainRuntime
        from med_autogrant.workspace_types import WorkspaceStateError

        runtime = MagDomainRuntime()
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            ws_v1 = self._complete_workspace(tmp_root, include_export_verdict=True)
            output_dir = tmp_root / "submission-ready"
            runtime.build_submission_ready_package(input_path=ws_v1, output_dir=output_dir)
            before = {p.name: p.read_bytes() for p in sorted(output_dir.glob("*.json"))}

            ws_other_data = json.loads(ws_v1.read_text(encoding="utf-8"))
            ws_other_data["grant_run_id"] = "nsfc-other-run-999"
            ws_other = tmp_root / "other-run.json"
            ws_other.write_text(json.dumps(ws_other_data, ensure_ascii=False), encoding="utf-8")

            with self.assertRaises(WorkspaceStateError):
                runtime.build_submission_ready_package(input_path=ws_other, output_dir=output_dir)

            after = {p.name: p.read_bytes() for p in sorted(output_dir.glob("*.json"))}
            self.assertEqual(before, after)

    def test_single_file_package_writers_cannot_interleave_or_tear_published_bundle(self) -> None:
        from unittest import mock
        from med_autogrant.domain_runtime import package_surface as delivery
        from med_autogrant.domain_runtime.substrate import MagDomainRuntime
        from med_autogrant.workspace_types import WorkspaceStateError

        runtime = MagDomainRuntime()
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            ws_v1 = self._complete_workspace(tmp_root, include_export_verdict=True)
            output_dir = tmp_root / "submission-ready"
            runtime.build_submission_ready_package(input_path=ws_v1, output_dir=output_dir)
            before = {p.name: p.read_bytes() for p in sorted(output_dir.glob("*.json"))}

            bundle_path = tmp_root / "standalone-bundle.json"
            final_path = tmp_root / "standalone-final.json"
            runtime.build_artifact_bundle(input_path=ws_v1, output_path=bundle_path)
            runtime.build_final_package(
                input_path=ws_v1,
                artifact_bundle_path=bundle_path,
                output_path=final_path,
            )

            # Single-file writers must refuse to overwrite members of an existing 4-file bundle.
            with self.assertRaises(WorkspaceStateError):
                runtime.build_final_package(
                    input_path=ws_v1,
                    artifact_bundle_path=bundle_path,
                    output_path=output_dir / "final-package.json",
                )
            with self.assertRaises(WorkspaceStateError):
                runtime.build_hosted_contract_bundle(
                    final_package_path=final_path,
                    output_path=output_dir / "hosted-contract-bundle.json",
                )
            with self.assertRaises(WorkspaceStateError):
                runtime.build_artifact_bundle(
                    input_path=ws_v1,
                    output_path=output_dir / "artifact-bundle.json",
                )

            # Also verify every single-file writer acquires _exclusive_package_dir_lock.
            lock_calls: list[Path] = []
            real_lock = delivery._exclusive_package_dir_lock

            def spy_lock(directory: Path):
                lock_calls.append(directory)
                return real_lock(directory)

            with mock.patch("med_autogrant.domain_runtime.package_surface._exclusive_package_dir_lock", side_effect=spy_lock):
                runtime.build_final_package(
                    input_path=ws_v1,
                    artifact_bundle_path=bundle_path,
                    output_path=tmp_root / "alt-final" / "final-package.json",
                )
                runtime.build_hosted_contract_bundle(
                    final_package_path=final_path,
                    output_path=tmp_root / "alt-hosted" / "hosted-contract-bundle.json",
                )
            self.assertEqual(
                lock_calls,
                [(tmp_root / "alt-final").resolve(), (tmp_root / "alt-hosted").resolve()],
            )
            after = {p.name: p.read_bytes() for p in sorted(output_dir.glob("*.json"))}
            self.assertEqual(before, after)

    def test_recover_after_commit_marker_finishes_forward_without_rollback(self) -> None:
        from med_autogrant.domain_runtime import package_surface as delivery

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pending = root / ".delivery.pending"
            targets = [root / name for name in ("a.json", "b.json", "c.json", "d.json")]
            pairs: dict[Path, Path] = {}
            for dest in targets:
                dest.write_text("v1", encoding="utf-8")
                staged = dest.with_suffix(".staged")
                staged.write_text("v2", encoding="utf-8")
                pairs[dest] = staged

            # Simulate crash right after commit marker is durable, before _finish_delivery completes.
            from unittest import mock

            with mock.patch("med_autogrant.domain_runtime.package_surface._finish_delivery", side_effect=RuntimeError("simulated crash")):
                with self.assertRaises(RuntimeError):
                    delivery._publish_delivery(pending, pairs)

            self.assertTrue((pending / delivery._COMMIT_MARKER_NAME).exists())
            self.assertTrue(all(dest.read_text(encoding="utf-8") == "v2" for dest in targets))
            delivery._recover_delivery(pending, tuple(targets))
            self.assertFalse(pending.exists())
            self.assertTrue(all(dest.read_text(encoding="utf-8") == "v2" for dest in targets))

    def test_grant_quality_scorecard_rejects_empty_dimensions_and_out_of_range_scores(self) -> None:
        from unittest import mock
        from med_autogrant.grant_quality import build_grant_quality_scorecard

        ws_doc = json.loads(FROZEN.read_text(encoding="utf-8"))
        with mock.patch("med_autogrant.grant_quality._QUALITY_DIMENSION_SPECS", ()):
            with self.assertRaisesRegex(ValueError, "至少需要一个评估维度"):
                build_grant_quality_scorecard(ws_doc)

        bad_dim = {
            "dimension_id": "d1",
            "label": "d1",
            "status": "watch",
            "score": -1,
            "summary": "bad",
            "blocking_issues": [],
            "evidence_gaps": [],
            "evidence_refs": [],
            "rollback_stage": None,
            "tracked_issues": [],
        }
        with mock.patch("med_autogrant.grant_quality._build_dimension_assessment", return_value=bad_dim):
            with self.assertRaisesRegex(ValueError, r"\[0, 100\]"):
                build_grant_quality_scorecard(ws_doc)

        over_dim = dict(bad_dim, score=101)
        with mock.patch("med_autogrant.grant_quality._build_dimension_assessment", return_value=over_dim):
            with self.assertRaisesRegex(ValueError, r"\[0, 100\]"):
                build_grant_quality_scorecard(ws_doc)

        bool_dim = dict(bad_dim, score=True)
        with mock.patch("med_autogrant.grant_quality._build_dimension_assessment", return_value=bool_dim):
            with self.assertRaisesRegex(ValueError, r"\[0, 100\]"):
                build_grant_quality_scorecard(ws_doc)

    @staticmethod
    def _workspace_with_export_verdict(tmp_root: Path) -> Path:
        workspace = deepcopy(json.loads(FROZEN.read_text(encoding="utf-8")))
        workspace["submission_ready_export_verdict"] = EXPORT_VERDICT
        output_path = tmp_root / "incomplete-with-export-verdict.json"
        output_path.write_text(json.dumps(workspace, ensure_ascii=False), encoding="utf-8")
        return output_path

    @staticmethod
    def _complete_workspace(tmp_root: Path, *, include_export_verdict: bool) -> Path:
        workspace = deepcopy(json.loads(FROZEN.read_text(encoding="utf-8")))
        workspace["application_drafts"][-1]["sections"].extend(
            [
                {"section_key": "plan", "section_title": "研究方案", "text": "完成通讯轴筛选、时间窗验证与功能阻断。", "linked_object_ids": ["question-immune-fibrosis", "arg-001", "fit-001"]},
                {"section_key": "innovation", "section_title": "创新点", "text": "以跨细胞通讯解释纤维化重塑机制。", "linked_object_ids": ["question-immune-fibrosis", "arg-001", "fit-001"]},
            ]
        )
        for item in workspace["preliminary_evidence_pack"]["evidence_items"]:
            item["gaps"] = []
        if include_export_verdict:
            workspace["submission_ready_export_verdict"] = EXPORT_VERDICT
        output_path = tmp_root / f"complete-{include_export_verdict}.json"
        output_path.write_text(json.dumps(workspace, ensure_ascii=False), encoding="utf-8")
        return output_path
