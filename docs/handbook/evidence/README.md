# HoneyBee Handbook Evidence Register

This directory stores structured evidence used to plan, draft, review, and
maintain the HoneyBee contributor and developer handbook.

## Files

- `claims.jsonl`: stable factual or policy claims used by handbook content.
- `observations.jsonl`: revision-specific evidence supporting or qualifying
  claims.
- `chapter-map.jsonl`: language-neutral chapter IDs and editorial readiness.

Each JSONL file contains one JSON object per non-empty line.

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
   ADR-083 is accepted design with implementation deferred at this baseline.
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
- `source_revision` identifies the Git revision inspected.
- Source paths and line ranges identify the inspected material at that
  revision; line numbers may change in later revisions.
- `observed_at` records when the evidence was inspected or supplied.
- `last_reviewed` records when a claim was last reconciled against evidence.
- CI evidence records its workflow run and job separately from source
  inspection.
- Missing chapter metadata is represented as `null`, not guessed.
- The register is editorial evidence, not a substitute for source code,
  tests, ADRs, or review.

## Current baseline

The initial register is tied to:

`efb14345a07caa55b64c686b1818dc14e3f14967`

This is the PR #301 merge revision publishing ADR-083 and ADR-084.

The initial research did not run local builds, tests, or browser runtime
verification. The successful PR #301 Ubuntu CI job is recorded as CI
evidence only.

## Scope of this initial edition

The initial Volume III chapter map preserves the approved 22 chapter IDs
and page allocations. Titles, scopes, objectives, and claim-to-chapter
mappings remain unresolved until the authoritative approved chapter
manifest is recovered or explicitly approved.
