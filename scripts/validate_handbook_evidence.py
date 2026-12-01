#!/usr/bin/env python3
"""Validate the HoneyBee handbook evidence register.

Structural validation is always performed. Pass --git-provenance to
additionally verify source blob hashes against each observation's
recorded Git revision.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any


IMPLEMENTATION_STATUSES = {
    "implemented", "partial", "accepted-design",
    "implementation-deferred", "unsupported", "unknown",
}
VERIFICATION_STATUSES = {
    "not-assessed", "test-present", "test-passed", "test-failed",
    "manual-verified", "manual-failed",
}
DOCUMENTATION_STATUSES = {
    "current", "stale", "contradictory", "missing", "requires-review",
}
CHAPTER_READINESS = {
    "blocked", "outline-ready", "evidence-ready", "draft-ready",
    "review-ready", "published",
}
TRANSLATION_STATUSES = {
    "synchronized", "translation-pending", "in-review",
    "not-yet-translated", "requires-technical-revalidation",
}

EXPECTED_ALLOCATIONS = {
    "V3-01": 14, "V3-02": 14, "V3-03": 16, "V3-04": 16,
    "V3-05": 11, "V3-06": 14, "V3-07": 11, "V3-08": 14,
    "V3-09": 10, "V3-10": 12, "V3-11": 14, "V3-12": 12,
    "V3-13": 16, "V3-14": 16, "V3-15": 14, "V3-16": 11,
    "V3-17": 11, "V3-18": 15, "V3-19": 13, "V3-20": 8,
    "V3-21": 8, "V3-22": 15,
}

CLAIM_FIELDS = {
    "claim_id", "subject", "statement", "implementation_status",
    "verification_status", "documentation_status", "last_reviewed", "tags",
}

OBSERVATION_COMMON_FIELDS = {
    "observation_id", "claim_id", "evidence_type", "result",
    "source_revision", "observed_at", "details",
}
OBSERVATION_OPTIONAL_FIELDS = {
    "source_path", "source_blob_hash", "line_start", "line_end",
    "job_id", "job_name", "pull_request", "workflow_path",
    "workflow_run_id",
}

# Fields required in addition to OBSERVATION_COMMON_FIELDS.
OBSERVATION_TYPE_FIELDS = {
    "accepted-adr": {
        "source_path", "source_blob_hash", "line_start", "line_end",
    },
    "baseline-provenance": set(),
    "ci-run": {
        "workflow_path", "workflow_run_id", "job_id",
        "job_name", "pull_request", "source_blob_hash",
    },
    "phase-validation-record": set(),
    "source-inspection": {
        "source_path", "source_blob_hash", "line_start", "line_end",
    },
    "test-source": {"source_path", "source_blob_hash"},
    "workflow-source-inspection": {
        "source_path", "source_blob_hash", "line_start", "line_end",
    },
}

CHAPTER_FIELDS = {
    "chapter_id", "volume", "page_allocation", "title", "title_ar", "scope",
    "objectives", "audience", "topics", "evidence_anchors",
    "prerequisite_chapters", "research_gaps", "readiness",
    "translation_status", "claim_ids", "metadata_sources", "notes",
}
BASELINE_FIELDS = {
    "baseline_id", "repository", "source_revision", "source_pull_request",
    "purpose", "established_by", "verification_scope", "notes",
}
BASELINE_SCOPE_FIELDS = {
    "repository_comparison", "local_builds", "tests", "browser_runtime", "ci",
}
CHAPTER_ID_RE = re.compile(r"^V([1-4])-([0-9]{2})$")
EXTERNAL_CHAPTER_ID_RE = re.compile(r"^V[1-2]-[0-9]{2}$")

SHA1_RE = re.compile(r"^[0-9a-fA-F]{40}$")


class Validator:
    def __init__(self, evidence_dir: Path, repo: Path, git_provenance: bool):
        self.evidence_dir = evidence_dir
        self.repo = repo
        self.git_provenance = git_provenance
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.claims: list[dict[str, Any]] = []
        self.observations: list[dict[str, Any]] = []
        self.chapters: list[dict[str, Any]] = []
        self.baseline: dict[str, Any] = {}
        self.chapter_warning_counts: dict[str, int] = {}

    def chapter_warning(self, message: str) -> None:
        self.chapter_warning_counts[message] = (
            self.chapter_warning_counts.get(message, 0) + 1
        )

    def error(self, where: str, message: str) -> None:
        self.errors.append(f"ERROR {where}: {message}")

    def warning(self, where: str, message: str) -> None:
        self.warnings.append(f"WARNING {where}: {message}")

    def load_jsonl(self, filename: str) -> list[dict[str, Any]]:
        path = self.evidence_dir / filename
        if not path.is_file():
            self.error(filename, "file is missing")
            return []

        records: list[dict[str, Any]] = []
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError) as exc:
            self.error(filename, f"cannot read file: {exc}")
            return []

        for line_number, raw in enumerate(lines, 1):
            if not raw.strip():
                continue
            where = f"{filename}:{line_number}"
            try:
                record = json.loads(raw)
            except json.JSONDecodeError as exc:
                self.error(where, f"invalid JSON: {exc.msg}")
                continue
            if not isinstance(record, dict):
                self.error(where, "each JSONL record must be an object")
                continue
            records.append(record)
        return records

    def require_fields(
        self, record: dict[str, Any], required: set[str], where: str
    ) -> None:
        for field in sorted(required - record.keys()):
            self.error(where, f"missing required field '{field}'")

    def check_string(
        self, record: dict[str, Any], field: str, where: str,
        *, nonempty: bool = True,
    ) -> None:
        value = record.get(field)
        if not isinstance(value, str):
            self.error(where, f"'{field}' must be a string")
        elif nonempty and not value.strip():
            self.error(where, f"'{field}' must not be empty")

    def check_date(self, record: dict[str, Any], field: str, where: str) -> None:
        value = record.get(field)
        if not isinstance(value, str):
            self.error(where, f"'{field}' must be an ISO date string")
            return
        try:
            if date.fromisoformat(value).isoformat() != value:
                raise ValueError
        except ValueError:
            self.error(where, f"'{field}' must use YYYY-MM-DD format")

    def check_sha(self, record: dict[str, Any], field: str, where: str) -> None:
        value = record.get(field)
        if not isinstance(value, str) or not SHA1_RE.fullmatch(value):
            self.error(where, f"'{field}' must be a full 40-character Git SHA-1")

    def check_unique_ids(
        self, records: list[dict[str, Any]], field: str, filename: str
    ) -> set[str]:
        seen: set[str] = set()
        for index, record in enumerate(records, 1):
            value = record.get(field)
            where = f"{filename}:record {index}"
            if not isinstance(value, str) or not value.strip():
                self.error(where, f"'{field}' must be a non-empty string")
                continue
            if value in seen:
                self.error(where, f"duplicate {field} '{value}'")
            seen.add(value)
        return seen

    def validate_claims(self) -> set[str]:
        self.claims = self.load_jsonl("claims.jsonl")
        ids = self.check_unique_ids(self.claims, "claim_id", "claims.jsonl")

        for index, record in enumerate(self.claims, 1):
            where = f"claims.jsonl:record {index}"
            self.require_fields(record, CLAIM_FIELDS, where)
            for field in ("claim_id", "subject", "statement"):
                self.check_string(record, field, where)
            self.check_date(record, "last_reviewed", where)

            for field, allowed in (
                ("implementation_status", IMPLEMENTATION_STATUSES),
                ("verification_status", VERIFICATION_STATUSES),
                ("documentation_status", DOCUMENTATION_STATUSES),
            ):
                value = record.get(field)
                if not isinstance(value, str) or value not in allowed:
                    self.error(where, f"'{field}' has invalid value {value!r}")

            tags = record.get("tags")
            if not isinstance(tags, list) or not all(
                isinstance(tag, str) and tag.strip() for tag in tags
            ):
                self.error(where, "'tags' must be an array of non-empty strings")
        return ids

    def validate_observations(self, claim_ids: set[str]) -> None:
        self.observations = self.load_jsonl("observations.jsonl")
        observation_ids = self.check_unique_ids(
            self.observations, "observation_id", "observations.jsonl"
        )
        del observation_ids  # Uniqueness is the relevant check here.

        claims_with_evidence: set[str] = set()
        for index, record in enumerate(self.observations, 1):
            where = f"observations.jsonl:record {index}"
            self.require_fields(record, OBSERVATION_COMMON_FIELDS, where)

            for field in ("observation_id", "claim_id", "evidence_type",
                          "result", "details"):
                self.check_string(record, field, where)
            self.check_date(record, "observed_at", where)
            self.check_sha(record, "source_revision", where)

            claim_id = record.get("claim_id")
            if isinstance(claim_id, str):
                if claim_id not in claim_ids:
                    self.error(where, f"references unknown claim_id '{claim_id}'")
                else:
                    claims_with_evidence.add(claim_id)

            evidence_type = record.get("evidence_type")
            if (
                not isinstance(evidence_type, str)
                or evidence_type not in OBSERVATION_TYPE_FIELDS
            ):
                self.error(where, f"unknown evidence_type {evidence_type!r}")
                continue

            required = (
                OBSERVATION_COMMON_FIELDS
                | OBSERVATION_TYPE_FIELDS[evidence_type]
            )
            self.require_fields(record, required, where)

            unknown = record.keys() - (
                OBSERVATION_COMMON_FIELDS | OBSERVATION_OPTIONAL_FIELDS
            )
            for field in sorted(unknown):
                self.warning(where, f"unrecognized field '{field}'")

            for field in ("source_path", "workflow_path", "source_blob_hash",
                          "job_id", "job_name", "workflow_run_id"):
                if field in record and record[field] is not None:
                    self.check_string(record, field, where)

            if record.get("source_blob_hash") is not None:
                self.check_sha(record, "source_blob_hash", where)

            start = record.get("line_start")
            end = record.get("line_end")
            if (start is None) != (end is None):
                self.error(where, "'line_start' and 'line_end' must be supplied together")
            for field, value in (("line_start", start), ("line_end", end)):
                if value is not None and (
                    not isinstance(value, int) or isinstance(value, bool) or value < 1
                ):
                    self.error(where, f"'{field}' must be a positive integer")
            if (
                isinstance(start, int) and not isinstance(start, bool)
                and isinstance(end, int) and not isinstance(end, bool)
                and start > end
            ):
                self.error(where, "'line_start' must not exceed 'line_end'")

            pr = record.get("pull_request")
            if pr is not None and (
                not isinstance(pr, int) or isinstance(pr, bool) or pr < 1
            ):
                self.error(where, "'pull_request' must be a positive integer")

            for field in ("source_path", "workflow_path"):
                value = record.get(field)
                if isinstance(value, str):
                    path_value = Path(value)
                    if path_value.is_absolute() or ".." in path_value.parts:
                        self.error(
                            where,
                            f"'{field}' must be repository-relative",
                        )

            if self.git_provenance:
                self.validate_git_observation(record, where)

        for claim_id in sorted(claim_ids - claims_with_evidence):
            self.error(
                f"claims.jsonl:{claim_id}",
                "claim has no supporting observation",
            )

    def validate_git_observation(
        self, record: dict[str, Any], where: str
    ) -> None:
        source_path = record.get("source_path") or record.get("workflow_path")
        blob_hash = record.get("source_blob_hash")
        revision = record.get("source_revision")

        # Some evidence types intentionally do not refer to a source file.
        if source_path is None and blob_hash is None:
            return
        if not all(isinstance(v, str) for v in (source_path, blob_hash, revision)):
            self.warning(where, "Git provenance cannot be checked: source metadata incomplete")
            return

        commit = subprocess.run(
            ["git", "-C", str(self.repo), "rev-parse", "--verify",
             f"{revision}^{{commit}}"],
            capture_output=True, text=True,
        )
        if commit.returncode != 0:
            self.warning(where, f"recorded revision {revision} is unavailable in this repository")
            return

        blob = subprocess.run(
            ["git", "-C", str(self.repo), "rev-parse", "--verify",
             f"{revision}:{source_path}"],
            capture_output=True, text=True,
        )
        if blob.returncode != 0:
            self.warning(
                where,
                f"cannot resolve '{source_path}' at recorded revision {revision}",
            )
            return

        actual = blob.stdout.strip().lower()
        if actual != blob_hash.lower():
            self.warning(
                where,
                f"source blob mismatch for '{source_path}' at {revision}: "
                f"recorded {blob_hash}, found {actual}",
            )

    def check_string_array(
        self, record: dict[str, Any], field: str, where: str,
        *, allow_empty: bool = True,
    ) -> list[str] | None:
        value = record.get(field)
        if not isinstance(value, list) or not all(
            isinstance(item, str) and item.strip() for item in value
        ):
            self.error(where, f"'{field}' must be an array of non-empty strings")
            return None
        if not allow_empty and not value:
            self.error(where, f"'{field}' must not be empty")
        return value

    def validate_baseline(self) -> None:
        path = self.evidence_dir / "baseline.json"
        if not path.is_file():
            self.error("baseline.json", "file is missing")
            return
        try:
            baseline = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError) as exc:
            self.error("baseline.json", f"cannot read file: {exc}")
            return
        except json.JSONDecodeError as exc:
            self.error("baseline.json", f"invalid JSON: {exc.msg}")
            return
        if not isinstance(baseline, dict):
            self.error("baseline.json", "must contain a JSON object")
            return

        self.baseline = baseline
        where = "baseline.json"
        self.require_fields(baseline, BASELINE_FIELDS, where)
        for field in (
            "baseline_id", "repository", "purpose", "established_by", "notes",
        ):
            self.check_string(baseline, field, where)
        self.check_sha(baseline, "source_revision", where)

        pr = baseline.get("source_pull_request")
        if not isinstance(pr, int) or isinstance(pr, bool) or pr < 1:
            self.error(where, "'source_pull_request' must be a positive integer")

        scope = baseline.get("verification_scope")
        if not isinstance(scope, dict):
            self.error(where, "'verification_scope' must be an object")
        else:
            self.require_fields(scope, BASELINE_SCOPE_FIELDS,
                                "baseline.json:verification_scope")
            for field in sorted(BASELINE_SCOPE_FIELDS):
                value = scope.get(field)
                if not isinstance(value, str) or not value.strip():
                    self.error(
                        "baseline.json:verification_scope",
                        f"'{field}' must be a non-empty string",
                    )

    def validate_baseline_relationships(self) -> None:
        if not self.baseline:
            return
        revision = self.baseline.get("source_revision")
        pr = self.baseline.get("source_pull_request")
        baseline_records = [
            item for item in self.observations
            if item.get("evidence_type") == "baseline-provenance"
        ]
        if not baseline_records:
            self.error(
                "observations.jsonl",
                "missing baseline-provenance observation for baseline.json",
            )
        elif isinstance(revision, str):
            if not any(item.get("source_revision") == revision
                       for item in baseline_records):
                self.error(
                    "observations.jsonl",
                    "no baseline-provenance observation matches baseline.json source_revision",
                )

        ci_records = [
            item for item in self.observations
            if item.get("evidence_type") == "ci-run"
        ]
        if isinstance(revision, str) and isinstance(pr, int) and not isinstance(pr, bool):
            if not any(
                item.get("source_revision") == revision
                and item.get("pull_request") == pr
                for item in ci_records
            ):
                self.error(
                    "observations.jsonl",
                    "no ci-run observation matches baseline.json source_revision "
                    "and source_pull_request",
                )

    def validate_chapters(self, claim_ids: set[str]) -> None:
        self.chapters = self.load_jsonl("chapter-map.jsonl")
        actual_chapter_ids = self.check_unique_ids(
            self.chapters, "chapter_id", "chapter-map.jsonl"
        )

        expected_ids = set(EXPECTED_ALLOCATIONS)
        if actual_chapter_ids != expected_ids:
            missing = sorted(expected_ids - actual_chapter_ids)
            extra = sorted(actual_chapter_ids - expected_ids)
            if missing:
                self.error("chapter-map.jsonl", f"missing chapter IDs: {', '.join(missing)}")
            if extra:
                self.error("chapter-map.jsonl", f"unexpected chapter IDs: {', '.join(extra)}")

        total = 0
        prerequisite_graph: dict[str, list[str]] = {}
        for index, record in enumerate(self.chapters, 1):
            where = f"chapter-map.jsonl:record {index}"
            self.require_fields(record, CHAPTER_FIELDS, where)

            for field in (
                "chapter_id", "volume", "title", "title_ar", "scope",
                "objectives", "audience", "notes",
            ):
                self.check_string(record, field, where)

            chapter_id = record.get("chapter_id")
            if record.get("volume") != "III":
                self.error(where, "'volume' must be 'III' for V3 chapter records")

            allocation = record.get("page_allocation")
            if (
                not isinstance(allocation, int)
                or isinstance(allocation, bool)
                or allocation < 1
            ):
                self.error(where, "'page_allocation' must be a positive integer")
            else:
                total += allocation
                if isinstance(chapter_id, str) and chapter_id in EXPECTED_ALLOCATIONS:
                    expected = EXPECTED_ALLOCATIONS[chapter_id]
                    if allocation != expected:
                        self.error(
                            where,
                            f"'{chapter_id}' allocation is {allocation}; expected {expected}",
                        )

            for field in ("topics", "evidence_anchors", "research_gaps",
                          "metadata_sources"):
                self.check_string_array(
                    record, field, where,
                    allow_empty=(field in {"research_gaps"}),
                )

            prerequisites = self.check_string_array(
                record, "prerequisite_chapters", where
            )
            if prerequisites is not None:
                if len(prerequisites) != len(set(prerequisites)):
                    self.error(where, "'prerequisite_chapters' contains duplicates")
                for prerequisite in prerequisites:
                    if not CHAPTER_ID_RE.fullmatch(prerequisite):
                        self.error(
                            where,
                            f"invalid prerequisite chapter ID '{prerequisite}'",
                        )
                    elif prerequisite == chapter_id:
                        self.error(where, "chapter must not depend on itself")
                    elif prerequisite.startswith("V3-"):
                        if prerequisite not in expected_ids:
                            self.error(
                                where,
                                f"references unknown Volume III prerequisite '{prerequisite}'",
                            )
                        elif isinstance(chapter_id, str):
                            prerequisite_graph.setdefault(chapter_id, []).append(
                                prerequisite
                            )

            mapped_claims = self.check_string_array(record, "claim_ids", where)
            if mapped_claims is not None:
                if len(mapped_claims) != len(set(mapped_claims)):
                    self.error(where, "'claim_ids' contains duplicates")
                for claim_id in mapped_claims:
                    if claim_id not in claim_ids:
                        self.error(where, f"references unknown claim_id '{claim_id}'")
                if not mapped_claims:
                    self.chapter_warning("no claims are mapped to this chapter")

            readiness = record.get("readiness")
            if not isinstance(readiness, str) or readiness not in CHAPTER_READINESS:
                self.error(where, f"invalid readiness value {readiness!r}")
            elif readiness == "blocked":
                self.chapter_warning("chapter readiness is blocked")

            translation = record.get("translation_status")
            if not isinstance(translation, str) or translation not in TRANSLATION_STATUSES:
                self.error(where, f"invalid translation_status {translation!r}")

        # Detect cycles only among Volume III chapters; Volume I/II prerequisites
        # are valid external references and are intentionally not expanded here.
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(chapter: str, trail: list[str]) -> None:
            if chapter in visiting:
                cycle = " -> ".join(trail + [chapter])
                self.error("chapter-map.jsonl", f"prerequisite cycle detected: {cycle}")
                return
            if chapter in visited:
                return
            visiting.add(chapter)
            for dependency in prerequisite_graph.get(chapter, []):
                visit(dependency, trail + [chapter])
            visiting.remove(chapter)
            visited.add(chapter)

        for chapter in sorted(prerequisite_graph):
            if chapter not in visited:
                visit(chapter, [])

        if total != 285:
            self.error("chapter-map.jsonl", f"page allocation total is {total}; expected 285")

    def run(self) -> int:
        claim_ids = self.validate_claims()
        self.validate_observations(claim_ids)
        self.validate_chapters(claim_ids)
        self.validate_baseline()
        self.validate_baseline_relationships()

        for message, count in sorted(self.chapter_warning_counts.items()):
            self.warnings.append(
                f"WARNING chapter-map.jsonl: {count} chapter(s): {message}"
            )

        for message in self.warnings:
            print(message)
        for message in self.errors:
            print(message)

        print(
            f"\nEvidence validation: {len(self.claims)} claims, "
            f"{len(self.observations)} observations, "
            f"{len(self.chapters)} chapters; "
            f"{len(self.errors)} error(s), {len(self.warnings)} warning(s)."
        )
        if self.git_provenance:
            print("Git provenance mode: enabled")
        return 1 if self.errors else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--evidence-dir", type=Path,
        default=Path("docs/handbook/evidence"),
        help="evidence directory (default: docs/handbook/evidence)",
    )
    parser.add_argument(
        "--repo", type=Path, default=Path("."),
        help="Git repository root used by --git-provenance (default: current directory)",
    )
    parser.add_argument(
        "--git-provenance", action="store_true",
        help="verify recorded source blob hashes at their historical Git revisions",
    )
    args = parser.parse_args()

    validator = Validator(
        evidence_dir=args.evidence_dir,
        repo=args.repo.resolve(),
        git_provenance=args.git_provenance,
    )
    return validator.run()


if __name__ == "__main__":
    sys.exit(main())
