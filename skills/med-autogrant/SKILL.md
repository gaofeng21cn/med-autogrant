---
name: med-autogrant
description: Medical grant planning, strategy, drafting, independent review, revision, and local submission-package preparation (including DOCX export) tied to a funding call or grant workspace.
---

# Med Auto Grant

Canonical OPL Agent/Package id: `mag` (`med-autogrant` is the repo/Skill locator). Research papers belong to MAS, slide decks to RCA, and standalone formatting to document tools.

## Tracks & Entry Actions

- **Express draft (`express_proposal_draft`)**: `specific_aims_and_structure -> proposal_authoring -> review_and_rebuttal` using [golden-exemplars.md](references/golden-exemplars.md).
- **Full campaign (`full_grant_campaign`)**: all 6 stages declared in `agent/stages/manifest.json` (`call_and_candidate_intake -> fundability_strategy -> specific_aims_and_structure -> proposal_authoring -> review_and_rebuttal -> package_and_submit_ready`).
- **OPL public actions**:
  - `open_grant_user_loop`: default end-to-end entry for a new or ongoing funding call.
  - `build_direct_entry`: bounded `proposal_authoring` when accepted call/strategy/structure refs already exist.
  - `build_submission_ready_package`: local `package_and_submit_ready` build with output directory and explicit human `submission_ready_export_gate`.

## CLI Usage (Domain Authority Target)

Behind OPL-generated surfaces (or for local maintenance), MAG exposes grouped `medautogrant` commands (`--format json|text`):

```bash
medautogrant workspace validate --input <workspace.json> --format json
medautogrant workspace summarize --input <workspace.json> --format json
medautogrant workspace discover-funding --input <discovery-input.json> --format json
medautogrant workspace select-profile --input <profile-input.json> --format json
medautogrant workspace quality-scorecard --input <workspace.json> --format json
medautogrant workspace route-report --input <workspace.json> --format json
medautogrant pass strategy-authoring --input <workspace.json> --output <out.json> --format json
medautogrant pass critique --input <workspace.json> --output <out.json> --format json
medautogrant pass revision --input <workspace.json> --output <out.json> --format json
medautogrant pass freeze --input <workspace.json> --output <out.json> --format json
medautogrant package submission-ready --input <workspace.json> --output-dir <dir> --format json
medautogrant package export-docx --input <workspace-or-proposal.json> --output <proposal.docx> --format json
```

Use plain workspace files (`*.md`, `*.pdf`, `*.bib`) directly with zero external vault dependency; mark missing PI-specific facts inline with `[AUTHOR INPUT: ...]`.

## Quality & Hard Stops

- Any readable draft, critique, partial package, or diagnostic is valid progress and route context; exhausted retry/review budgets finish as `completed_with_quality_debt` (blocking ready/export claims, never blocking stage transitions).
- Only executor unavailability, wrong target identity/currentness, permission/authority boundaries, missing protected material, irreversible external portal submission, or explicit human decisions may hard-stop progress.
- `submission-ready` means a local package passed MAG gates; portal upload, signatures, and certification require explicit human authority.

## Progressive References

- [references/stage-rubrics.md](references/stage-rubrics.md) — 6-stage entry/exit rubrics, prompts, and scholar-skill binding (`refs-only`).
- [references/gates-and-authority.md](references/gates-and-authority.md) — Fundability, quality, export, authority boundaries, and durable knowledge ownership.
- [references/golden-exemplars.md](references/golden-exemplars.md) — NSFC/NIH contrastive exemplars and anti-cliché blacklist.
- `agent/stages/manifest.json` & `contracts/scholar_skill_binding_contract.json` — machine stage graph and required dependency contract.
