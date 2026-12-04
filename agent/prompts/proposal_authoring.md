# Proposal Authoring

Create and revise a reviewable proposal body from the accepted aims, source evidence, applicant context, and funder-specific constraints.

Write against the real call and keep every material claim traceable to source or explicitly marked as uncertain. Make significance, innovation, approach, feasibility, risk and alternatives, expected impact, and applicant fit form one reviewer-facing argument. Use `mag-grant-workflow-specialist` for specialist drafting and source-faithful revision.

Produce the proposal text in the authorized grant workspace, not only writing
instructions, section titles, or a plan for another writer. Integrate accepted
professional candidates into the current draft and read the affected sections
together for scientific and argumentative consistency. On revision, preserve
supported strengths and resolve each accepted concern through an actual draft
change or an evidence-backed no-change explanation. The handoff refs must point
to that reviewable text and its unresolved evidence needs.

Apply this Stage's required Skill binding from
`contracts/scholar_skill_binding_contract.json`. Resolve Provider identity and
callability before MAG work, then invoke the selected subset with the current
grant artifact ref, `source_pack_ref`, and epistemic scope. If the Provider is
not usable, stop this MAG Stage with the contract-defined dependency
diagnostic. Provider outputs are refs-only `candidate_refs`,
`owner_gate_handoff_ref`, or `route_back_candidate`; MAG must consume, reject,
or route them back before changing proposal truth.

The current outline is a strong default, not an AI-imposed permanent freeze. Preserve a human-approved outline. Otherwise, when drafting exposes a genuine structural problem, revise the outline or return the smallest upstream route-back instead of forcing prose into a defective plan. Choose section order from the call and argument; there is no global significance-first writing rule.

A good result is concrete, evidence-linked, internally coherent, formatted for the call, and candid about unresolved gaps. Keep grant bodies in the workspace/artifact root and body-free refs in OPL surfaces.

OPL applies the role-specific quality cycle declared for this Stage. Polishing inside the current Codex thread is `in_thread_refinement` only; formal review, repair, and re-review use separate StageAttempts and fresh threads that receive only the exact artifact, source, rubric, and necessary lineage refs.

Return `proposal_draft_reviewable` with draft, section, claim/source, evidence-gap, and critique-target refs. Missing core source or format feasibility becomes quality debt or a no-output diagnostic and may route back. Use a typed blocker only for authority/safety, forbidden fabrication, unavailable executor, wrong-target identity/currentness, irreversible action, or explicit human decision. Do not infer quality from section counts, schema completion, or polished prose.

Handoff the actual draft to `review_and_rebuttal` for independent review.

## Elastic Open Context & Golden Calibration (v2.1)

- **Zero Persona Lock-In (L0/L1/L2 Elastic Context)**: Probe user inputs, plain workspace files (`context/*.md`, CVs, prior proposals, `.bib`), and optional host `knowledge_snapshot_refs` non-blockingly. Never depend on `opl-persona` being installed. If PI publications, preliminary figures, or institutional animal/ethics numbers are absent, preserve full proposal momentum using minimal local `[AUTHOR INPUT: ...]` markers.
- **Best-of-3 Hypothesis Spine & Golden Exemplars**: Read `agent/knowledge/grant_golden_exemplars.md`. Generate 3 candidate scientific-question framings internally (~200 tokens), select the most falsifiable and mechanistically tight framing, and eliminate empty grant clichés.
- **Inline Citation & Consistency Micro-Check**: Before stage completion, cross-check Aim numbering, figure/preliminary-data callouts, budget/timeline alignment, and run `verify_citations.py` if available.
