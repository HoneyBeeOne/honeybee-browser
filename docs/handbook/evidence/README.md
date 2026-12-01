# HoneyBee Handbook Evidence Register

This directory stores structured evidence used to plan, draft, review, and
maintain the HoneyBee contributor and developer handbook.

## Files

- `chapter-map.jsonl`: the authoritative, language-neutral chapter inventory.
  It records editorial structure and planning metadata for each chapter.
- `claims.jsonl`: stable factual or policy claims used by handbook content.
- `observations.jsonl`: revision-specific evidence supporting or qualifying
  claims.
- `baseline.json`: the source revision used as the initial handbook research
  baseline. Individual observations retain their own `source_revision`.

Each JSONL file contains one JSON object per non-empty line. JSON documents
contain one complete JSON object.

## Chapter inventory

The chapter inventory is the source of truth for chapter identity and editorial
planning. Its fields include:

- Stable ID, volume, and corrected page allocation.
- English title and Arabic working-title placeholder.
- Scope, learning objectives, intended audience, and topic outline.
- Planned evidence anchors and prerequisite chapter references.
- Research gaps, editorial readiness, and translation status.
- `claim_ids`, which link chapters to actual records in `claims.jsonl`.
- `metadata_sources`, which records where recovered editorial metadata came
  from.

Arabic titles recovered from Phase 1 are working placeholders. They are not
approved translations, and `translation_status` remains
`not-yet-translated`. `evidence_anchors` are planned research references;
they do not establish that a claim has been verified. A chapter should receive
a `claim_ids` entry only when an existing claim genuinely supports its scope.

Volume III retains its 22 stable chapter IDs and the corrected Phase 3A page
allocations totaling 285 pages. The superseded Phase 1 page allocations are not
used.

The Phase 3B validator checks all 17 chapter inventory fields, including array element types,
chapter and claim references, prerequisite self-reference/duplicate/cycle checks, and the fixed
Volume III page allocations. Volume I and II prerequisite IDs are accepted as external references;
their inventories are outside this register. Planned evidence anchors remain editorial references,
not verified claims.

The validator also checks the structure of `baseline.json` and requires its source revision to
match a baseline-provenance observation and its source revision/pull-request pair to match a CI
observation. Optional Git provenance mode continues to verify source blob hashes at each
observation's own recorded revision.

## Evidence principles

1. A claim is not evidence. Each substantive claim should reference one or
   more observations.
2. Source inspection establishes what the inspected source says or does; it
   does not establish that the behavior works correctly.
3. A test found in the source is `test-present`, not `test-passed`.
4. A successful CI run is evidence for that specific revision, workflow,
   job, and environment. It is not proof of browser conformance or manual
   rendering correctness.
5. Manual verification must record the tested revision, environment,
   procedure, and observed result.
6. Accepted design and implementation are separate states. In particular,
   ADR-083 is accepted design with implementation deferred at the initial
   baseline.
7. Unknown or unverified facts must remain explicitly unknown. Do not turn
   absence of evidence into a claim of unsupported functionality.
8. Historical observations are retained. New evidence should normally add
   observations rather than silently rewriting historical results.
9. Reassess observations when the source revision changes. A claim may need
   review when its supporting source or policy changes.

## Status vocabulary

### Implementation status

- `implemented`
- `partial`
- `accepted-design`
- `implementation-deferred`
- `unsupported`
- `unknown`

### Verification status

- `not-assessed`
- `test-present`
- `test-passed`
- `test-failed`
- `manual-verified`
- `manual-failed`

### Documentation status

- `current`
- `stale`
- `contradictory`
- `missing`
- `requires-review`

### Chapter readiness

- `blocked`
- `outline-ready`
- `evidence-ready`
- `draft-ready`
- `review-ready`
- `published`

### Translation status

- `synchronized`
- `translation-pending`
- `in-review`
- `not-yet-translated`
- `requires-technical-revalidation`

## Record conventions

- IDs are stable and must not be reused for unrelated records.
- `source_revision` identifies the Git revision inspected for an observation.
- Source paths and line ranges identify the inspected material at that
  revision; line numbers may change in later revisions.
- `observed_at` records when the evidence was inspected or supplied.
- `last_reviewed` records when a claim was last reconciled against evidence.
- CI evidence records its workflow run and job separately from source
  inspection.
- Unresolved metadata must be represented explicitly; do not guess.
- The register is editorial evidence, not a substitute for source code,
  tests, ADRs, or review.

## Initial source baseline

The initial research baseline is recorded in `baseline.json`:

`efb14345a07caa55b64c686b1818dc14e3f14967`

This is the PR #301 merge revision publishing ADR-083 and ADR-084. It is a
historical research baseline, not a claim that later `main` revisions are
identical. Observations retain their own revisions.

The initial research did not run local builds, tests, or browser runtime
verification. The successful PR #301 Ubuntu CI job is recorded as CI
evidence only.

## Current inventory status

The Volume III chapter inventory has recovered the Phase 1 editorial metadata
and reconciled it with the corrected Phase 3A manifest. Editorial outlines are
marked `outline-ready`; this does not mean the chapters are evidence-ready or
draft-ready. Chapter-to-claim mapping remains pending and no claims or
observations have been changed by this inventory recovery.
