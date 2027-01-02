# Gates, Authority & Knowledge Ownership

## Authority Boundary

- **MAG owns**: domain truth, fundability verdict, authoring quality verdict, submission-ready export verdict, package authority, memory accept/reject decisions, and MAG owner receipts.
- **OPL owns**: descriptor/manifest transport, StageRun lifecycle, queue/wakeup, source snapshots, and generated read models. OPL cannot write grant truth, authorize quality/export, or infer readiness from schema/descriptor validation or provider completion.
- **Decisive routing**: a decisive Codex attempt picks forward/repeat/skip/route-back; `opl_stage_run_controller` validates and materializes transitions. Static transition tables and numeric scorecards cannot overrule semantic routing.

## Quality & Export Gates

- **Fundability**: Survives "why this applicant, why this call, why now, why fundable, what risk remains". Rejected or weak fit yields quality debt (`call_fit_rejected`, `fatal_review_risk`, `fundability_evidence_insufficient`) and routes back cleanly.
- **Authoring Quality**: Claims stay traceable to evidence or `[AUTHOR INPUT: ...]` cues; independent review evidence must come from separate review execution, never producer self-approval.
- **Export & Package**: `package_and_submit_ready` always emits `submission_ready=false` candidates until current review evidence, release integrity, and an explicit MAG export verdict + human `submission_ready_export_gate` exist. External portal upload/signatures always stay behind human authority.
- **Hard stops only**: unavailable executor, wrong-target identity/currentness, permission/authority boundary, missing protected credentials/material, irreversible external action, or explicit human decision.

## Durable Knowledge & Source Ownership

- Bind workspace Markdown folders (and any user-selected Obsidian notes) in place across `product`, `owner`, `topic`, and `project` scopes (`content_kind`: `mechanism | policy | state | decision`). Do not create a competing editable memory copy.
- Standalone runs need zero external vault or `opl-persona`; plain `*.md`, `*.pdf`, `*.bib` files in the workspace are canonical inputs.
- Propose reusable lessons to their true owner/scope via `domain-memory/propose` -> `domain-memory/decide`; private project results never auto-promote into the product package.
