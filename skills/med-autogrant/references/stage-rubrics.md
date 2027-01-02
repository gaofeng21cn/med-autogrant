# Stage Rubrics & Prompts

Each stage uses MAG's required scholarly dependency binding from `contracts/scholar_skill_binding_contract.json`. Resolve provider identity and callability before MAG work, and pass the active artifact ref, `source_pack_ref`, and epistemic scope. Provider outputs are refs-only `candidate_refs`, `owner_gate_handoff_ref`, or `route_back_candidate`; MAG retains verdict and routing authority.

Formal review, repair, and re-review run in fresh StageAttempts receiving only exact artifact, source, rubric, and lineage refs. In-thread polishing is `in_thread_refinement` only.

## 1. `call_and_candidate_intake` (producer)
- **Goal**: Lock the funding call, applicant/team context, eligibility, deadlines, format constraints, review criteria, and source gaps.
- **Checks**: Separate confirmed facts from interpretation; never retarget a locked call silently or invent sponsor rules. Missing call/eligibility evidence stays explicit as an evidence-gap diagnostic.
- **Output / Handoff**: `call_candidate_intake_ready` with traceable source refs read, call-lock status, unresolved gaps, and questions for `fundability_strategy`.

## 2. `fundability_strategy` (producer)
- **Goal**: Evaluate whether the locked call and proposal strategy are competitively fundable before committing full drafting effort.
- **Checks**: Assess call fit, eligibility, novelty, feasibility, cohort/data access, reviewer risks, mitigation plan, and strategy memory refs. Weak fit is a domain result and route-back input, not a launch blocker.
- **Output / Handoff**: `fundability_strategy_gate_recorded` with proceed/repair/retarget/stop recommendation, top reviewer risks, and conditions for `specific_aims_and_structure`.

## 3. `specific_aims_and_structure` (producer)
- **Goal**: Convert the accepted strategy into a falsifiable scientific question, coherent Specific Aims, technical route, innovation points, and evidence-mapped outline.
- **Checks**: Apply `references/golden-exemplars.md`; avoid generic textbook summaries or technique-as-question framing. Map every aim to preliminary evidence or `[AUTHOR INPUT: ...]` cues.
- **Output / Handoff**: `specific_aims_structure_accepted` with aims, claim-to-evidence map, section outline, and open gaps for `proposal_authoring`.

## 4. `proposal_authoring` (producer)
- **Goal**: Draft or revise the full proposal body (or targeted sections in `express_proposal_draft`) strictly aligned with accepted aims, locked call rules, and workspace facts.
- **Checks**: Ground claims in real workspace sources; preserve `[AUTHOR INPUT: ...]` markers instead of fabricating preliminary data or prior publications; keep formatting and length aligned to sponsor requirements.
- **Output / Handoff**: `proposal_draft_reviewable` with updated draft refs, unresolved `[AUTHOR INPUT: ...]` list, and draft-to-aim alignment notes for `review_and_rebuttal`.

## 5. `review_and_rebuttal` (reviewer — cross-stage meta review)
- **Goal**: Independently critique the whole grant from a skeptical reviewer perspective and route each defect to its earliest owning stage.
- **Checks**: Score necessity/scientific value, innovation, feasibility, applicant fit, statistical/methodological rigor, and reference integrity. Record point-by-point revision actions; never self-approve without independent execution/review evidence.
- **Output / Handoff**: `grant_review_gate_receipt_recorded` with findings, owning stage route-backs, quality debt summary, and candidate readiness signal for `package_and_submit_ready`.

## 6. `package_and_submit_ready` (producer + human gate)
- **Goal**: Assemble the frozen local delivery package (`artifact-bundle.json`, `final-package.json`, `hosted-contract-bundle.json`, `submission-ready-package.json`, plus optional `.docx` export) and run MAG export checks.
- **Checks**: Fix only assembly, manifest, and provenance projection here; route scientific/content/evidence defects back to the earliest owning stage. Require explicit human `submission_ready_export_gate` approval before claiming `submission-ready` or performing portal submission.
- **Output / Handoff**: `submission_ready_package_candidate_ref_recorded`, `opl_stage_review_receipt_ref_recorded`, and `mag_submission_ready_export_verdict_or_owner_receipt_ref_recorded`.
