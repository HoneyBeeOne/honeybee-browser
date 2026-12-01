#!/usr/bin/env python3
"""Unit tests for the HoneyBee handbook evidence validator."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from validate_handbook_evidence import Validator  # noqa: E402


EVIDENCE = ROOT / "docs" / "handbook" / "evidence"


def read_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def write_jsonl(path: Path, records: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(record) + "\n" for record in records),
        encoding="utf-8",
    )


class ValidatorTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.temp_path = Path(self.temp.name)
        self.evidence_dir = self.temp_path / "evidence"
        shutil.copytree(EVIDENCE, self.evidence_dir)

    def validator(self, *, git_provenance: bool = False,
                  repo: Path | None = None) -> Validator:
        return Validator(
            evidence_dir=self.evidence_dir,
            repo=repo or self.temp_path,
            git_provenance=git_provenance,
        )

    def run_validator(self, validator: Validator) -> tuple[int, str]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = validator.run()
        return result, output.getvalue()

    def load_records(self, filename: str) -> list[dict]:
        return read_jsonl(self.evidence_dir / filename)

    def save_records(self, filename: str, records: list[dict]) -> None:
        write_jsonl(self.evidence_dir / filename, records)


class StructuralValidationTests(ValidatorTestCase):
    def test_current_register_has_no_errors(self) -> None:
        validator = self.validator()
        result, output = self.run_validator(validator)

        self.assertEqual(result, 0)
        self.assertEqual(validator.errors, [])
        self.assertEqual(len(validator.claims), 6)
        self.assertEqual(len(validator.observations), 15)
        self.assertEqual(len(validator.chapters), 22)
        self.assertIn("0 error(s), 1 warning(s)", output)

    def test_malformed_json_is_reported(self) -> None:
        path = self.evidence_dir / "observations.jsonl"
        with path.open("a", encoding="utf-8") as stream:
            stream.write('{"observation_id": broken json}\n')

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any("invalid JSON" in e for e in validator.errors))

    def test_non_object_jsonl_record_is_reported(self) -> None:
        path = self.evidence_dir / "claims.jsonl"
        with path.open("a", encoding="utf-8") as stream:
            stream.write("[]\n")

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any("must be an object" in e for e in validator.errors))

    def test_missing_evidence_file_is_reported(self) -> None:
        (self.evidence_dir / "claims.jsonl").unlink()

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any("claims.jsonl: file is missing" in e
                            for e in validator.errors))

    def test_invalid_claim_status_is_reported(self) -> None:
        claims = self.load_records("claims.jsonl")
        claims[0]["implementation_status"] = "almost-implemented"
        self.save_records("claims.jsonl", claims)

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any("implementation_status" in e
                            for e in validator.errors))

    def test_invalid_claim_tags_are_reported(self) -> None:
        claims = self.load_records("claims.jsonl")
        claims[0]["tags"] = ["valid", 42]
        self.save_records("claims.jsonl", claims)

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any("'tags' must be an array" in e
                            for e in validator.errors))

    def test_duplicate_claim_ids_are_reported(self) -> None:
        claims = self.load_records("claims.jsonl")
        claims.append(dict(claims[0]))
        self.save_records("claims.jsonl", claims)

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any("duplicate claim_id" in e
                            for e in validator.errors))

    def test_observation_unknown_claim_reference_is_reported(self) -> None:
        observations = self.load_records("observations.jsonl")
        observations[0]["claim_id"] = "DOES-NOT-EXIST"
        self.save_records("observations.jsonl", observations)

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any("references unknown claim_id" in e
                            for e in validator.errors))

    def test_invalid_evidence_type_is_reported_without_crashing(self) -> None:
        observations = self.load_records("observations.jsonl")
        observations[0]["evidence_type"] = ["not", "a", "string"]
        self.save_records("observations.jsonl", observations)

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any("unknown evidence_type" in e
                            for e in validator.errors))

    def test_invalid_observation_date_and_sha_are_reported(self) -> None:
        observations = self.load_records("observations.jsonl")
        observations[0]["observed_at"] = "29-11-2026"
        observations[0]["source_revision"] = "abc"
        self.save_records("observations.jsonl", observations)

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any("observed_at" in e for e in validator.errors))
        self.assertTrue(any("source_revision" in e for e in validator.errors))

    def test_workflow_path_must_be_repository_relative(self) -> None:
        observations = self.load_records("observations.jsonl")
        ci_observation = next(
            item for item in observations
            if item["evidence_type"] == "ci-run"
        )
        ci_observation["workflow_path"] = "../outside/build.yml"
        self.save_records("observations.jsonl", observations)

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any(
            "'workflow_path' must be repository-relative" in error
            for error in validator.errors
        ))

    def test_chapter_allocation_mismatch_is_reported(self) -> None:
        chapters = self.load_records("chapter-map.jsonl")
        chapters[0]["page_allocation"] += 1
        self.save_records("chapter-map.jsonl", chapters)

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any("allocation is" in e for e in validator.errors))
        self.assertTrue(any("page allocation total" in e
                            for e in validator.errors))

    def test_invalid_chapter_status_types_do_not_crash(self) -> None:
        chapters = self.load_records("chapter-map.jsonl")
        chapters[0]["readiness"] = {"unexpected": "object"}
        chapters[0]["translation_status"] = ["unexpected"]
        chapters[0]["chapter_id"] = ["unexpected"]
        self.save_records("chapter-map.jsonl", chapters)

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any("readiness" in e for e in validator.errors))
        self.assertTrue(any("translation_status" in e
                            for e in validator.errors))
        self.assertTrue(any("chapter_id" in e for e in validator.errors))

    def test_chapter_claim_mapping_uses_claim_ids(self) -> None:
        chapters = self.load_records("chapter-map.jsonl")
        chapters[0]["claim_ids"] = ["DOM-OWN-001"]
        self.save_records("chapter-map.jsonl", chapters)

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 0)
        self.assertFalse(any("unknown claim_id" in e
                             for e in validator.errors))

    def test_unknown_chapter_claim_reference_is_reported(self) -> None:
        chapters = self.load_records("chapter-map.jsonl")
        chapters[0]["claim_ids"] = ["UNKNOWN-CLAIM"]
        self.save_records("chapter-map.jsonl", chapters)

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any("references unknown claim_id" in e
                            for e in validator.errors))

    def test_chapter_warnings_are_aggregated(self) -> None:
        validator = self.validator()
        result, output = self.run_validator(validator)

        self.assertEqual(result, 0)
        self.assertIn(
            "WARNING chapter-map.jsonl: 22 chapter(s): "
            "no claims are mapped to this chapter",
            output,
        )
        self.assertEqual(
            sum(1 for line in output.splitlines()
                if line.startswith("WARNING chapter-map.jsonl:")),
            1,
        )


    def test_recovered_chapter_metadata_is_validated(self) -> None:
        chapters = self.load_records("chapter-map.jsonl")
        chapters[0]["topics"] = ["valid", 42]
        self.save_records("chapter-map.jsonl", chapters)

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any("'topics' must be an array" in e
                            for e in validator.errors))

    def test_empty_required_chapter_metadata_is_reported(self) -> None:
        chapters = self.load_records("chapter-map.jsonl")
        chapters[0]["audience"] = "  "
        self.save_records("chapter-map.jsonl", chapters)

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any("'audience' must not be empty" in e
                            for e in validator.errors))

    def test_duplicate_prerequisites_are_reported(self) -> None:
        chapters = self.load_records("chapter-map.jsonl")
        chapters[0]["prerequisite_chapters"] *= 2
        self.save_records("chapter-map.jsonl", chapters)

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any("'prerequisite_chapters' contains duplicates" in e
                            for e in validator.errors))

    def test_self_prerequisite_is_reported(self) -> None:
        chapters = self.load_records("chapter-map.jsonl")
        chapters[0]["prerequisite_chapters"] = ["V3-01"]
        self.save_records("chapter-map.jsonl", chapters)

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any("chapter must not depend on itself" in e
                            for e in validator.errors))

    def test_prerequisite_cycle_is_reported(self) -> None:
        chapters = self.load_records("chapter-map.jsonl")
        chapters[0]["prerequisite_chapters"] = ["V3-02"]
        chapters[1]["prerequisite_chapters"] = ["V3-01"]
        self.save_records("chapter-map.jsonl", chapters)

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any("prerequisite cycle detected" in e
                            for e in validator.errors))

    def test_external_volume_one_and_two_prerequisites_are_valid(self) -> None:
        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 0)
        self.assertFalse(any("prerequisite" in e for e in validator.errors))

    def test_missing_baseline_is_reported(self) -> None:
        (self.evidence_dir / "baseline.json").unlink()

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any("baseline.json: file is missing" in e
                            for e in validator.errors))

    def test_malformed_baseline_json_is_reported(self) -> None:
        (self.evidence_dir / "baseline.json").write_text(
            "{invalid json", encoding="utf-8"
        )

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any("baseline.json: invalid JSON" in e
                            for e in validator.errors))

    def test_baseline_revision_must_match_provenance_observation(self) -> None:
        baseline = json.loads(
            (self.evidence_dir / "baseline.json").read_text(encoding="utf-8")
        )
        baseline["source_revision"] = "a" * 40
        (self.evidence_dir / "baseline.json").write_text(
            json.dumps(baseline) + "\n", encoding="utf-8"
        )

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any("no baseline-provenance observation matches" in e
                            for e in validator.errors))

    def test_baseline_pull_request_must_match_ci_observation(self) -> None:
        baseline = json.loads(
            (self.evidence_dir / "baseline.json").read_text(encoding="utf-8")
        )
        baseline["source_pull_request"] = 999
        (self.evidence_dir / "baseline.json").write_text(
            json.dumps(baseline) + "\n", encoding="utf-8"
        )

        validator = self.validator()
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 1)
        self.assertTrue(any("no ci-run observation matches" in e
                            for e in validator.errors))



class GitProvenanceTests(ValidatorTestCase):
    def git(self, repo: Path, *args: str) -> str:
        result = subprocess.run(
            ["git", "-C", str(repo), *args],
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout.strip()

    def make_git_repo(self) -> tuple[Path, str]:
        repo = self.temp_path / "git-repo"
        repo.mkdir()
        self.git(repo, "init")
        self.git(repo, "config", "user.email", "validator-test@example.invalid")
        self.git(repo, "config", "user.name", "Validator Test")

        source = repo / "sample.txt"
        source.write_text("historical content\n", encoding="utf-8")
        workflow = repo / ".github" / "workflows" / "build.yml"
        workflow.parent.mkdir(parents=True)
        workflow.write_text("name: Build and Test\n", encoding="utf-8")
        self.git(repo, "add", "sample.txt", ".github/workflows/build.yml")
        self.git(repo, "commit", "-m", "initial evidence source")

        revision = self.git(repo, "rev-parse", "HEAD")
        return repo, revision

    def replace_register_with_observation(
        self, observation: dict, repo: Path
    ) -> None:
        claims = self.load_records("claims.jsonl")[:1]
        claims[0]["claim_id"] = "TEST-CLAIM"
        self.save_records("claims.jsonl", claims)

        observation["claim_id"] = "TEST-CLAIM"
        revision = observation["source_revision"]
        workflow_path = ".github/workflows/build.yml"
        try:
            workflow_hash = self.git(
                repo, "rev-parse", f"{revision}:{workflow_path}"
            )
        except subprocess.CalledProcessError:
            # An unavailable revision should remain a warning in Git mode.
            workflow_hash = "c" * 40

        baseline_observation = {
            "observation_id": "OBS-TEST-BASELINE",
            "claim_id": "TEST-CLAIM",
            "evidence_type": "baseline-provenance",
            "result": "verified-clean-checkout",
            "source_revision": revision,
            "observed_at": "2026-11-30",
            "details": "Synthetic baseline provenance for isolated Git test.",
        }
        ci_observation = {
            "observation_id": "OBS-TEST-CI",
            "claim_id": "TEST-CLAIM",
            "evidence_type": "ci-run",
            "result": "successful",
            "source_revision": revision,
            "observed_at": "2026-11-30",
            "details": "Synthetic CI evidence for isolated Git test.",
            "workflow_path": workflow_path,
            "source_blob_hash": workflow_hash,
            "workflow_run_id": "12345",
            "job_id": "67890",
            "job_name": "Build and Test",
            "pull_request": 1,
        }
        self.save_records(
            "observations.jsonl",
            [observation, baseline_observation, ci_observation],
        )

        baseline_path = self.evidence_dir / "baseline.json"
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        baseline["source_revision"] = revision
        baseline["source_pull_request"] = 1
        baseline_path.write_text(
            json.dumps(baseline, indent=2) + "\n", encoding="utf-8"
        )

        chapters = self.load_records("chapter-map.jsonl")
        chapters[0]["claim_ids"] = ["TEST-CLAIM"]
        self.save_records("chapter-map.jsonl", chapters)

    def test_historical_blob_is_checked_at_recorded_revision(self) -> None:
        repo, revision = self.make_git_repo()
        blob_hash = self.git(repo, "rev-parse", f"{revision}:sample.txt")

        # Change the working tree after the recorded commit. Validation must
        # still compare against the historical revision, not the working tree.
        (repo / "sample.txt").write_text("new working tree content\n",
                                         encoding="utf-8")

        observation = {
            "observation_id": "OBS-TEST",
            "claim_id": "TEST-CLAIM",
            "evidence_type": "source-inspection",
            "result": "source-confirmed",
            "source_revision": revision,
            "observed_at": "2026-11-30",
            "details": "Test historical blob verification.",
            "source_path": "sample.txt",
            "source_blob_hash": blob_hash,
            "line_start": 1,
            "line_end": 1,
        }
        self.replace_register_with_observation(observation, repo)

        validator = self.validator(git_provenance=True, repo=repo)
        result, output = self.run_validator(validator)

        self.assertEqual(result, 0)
        self.assertFalse(any("source blob mismatch" in warning
                             for warning in validator.warnings))
        self.assertIn("Git provenance mode: enabled", output)

    def test_ci_workflow_path_is_used_for_blob_verification(self) -> None:
        repo = self.temp_path / "ci-repo"
        repo.mkdir()
        self.git(repo, "init")
        self.git(repo, "config", "user.email", "validator-test@example.invalid")
        self.git(repo, "config", "user.name", "Validator Test")

        workflow = repo / ".github" / "workflows" / "build.yml"
        workflow.parent.mkdir(parents=True)
        workflow.write_text("name: Build and Test\n", encoding="utf-8")
        self.git(repo, "add", ".github/workflows/build.yml")
        self.git(repo, "commit", "-m", "add workflow")

        revision = self.git(repo, "rev-parse", "HEAD")
        blob_hash = self.git(
            repo, "rev-parse", f"{revision}:.github/workflows/build.yml"
        )

        observation = {
            "observation_id": "OBS-CI-TEST",
            "claim_id": "TEST-CLAIM",
            "evidence_type": "ci-run",
            "result": "successful",
            "source_revision": revision,
            "observed_at": "2026-11-30",
            "details": "Test CI workflow provenance.",
            "workflow_path": ".github/workflows/build.yml",
            "source_blob_hash": blob_hash,
            "workflow_run_id": "12345",
            "job_id": "67890",
            "job_name": "Build and Test",
            "pull_request": 1,
        }
        self.replace_register_with_observation(observation, repo)

        validator = self.validator(git_provenance=True, repo=repo)
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 0)
        self.assertFalse(any("source metadata incomplete" in warning
                             for warning in validator.warnings))
        self.assertFalse(any("cannot resolve" in warning
                             for warning in validator.warnings))

    def test_unavailable_revision_produces_warning_not_error(self) -> None:
        repo, _ = self.make_git_repo()
        observation = {
            "observation_id": "OBS-MISSING-REV",
            "claim_id": "TEST-CLAIM",
            "evidence_type": "source-inspection",
            "result": "source-confirmed",
            "source_revision": "a" * 40,
            "observed_at": "2026-11-30",
            "details": "Test unavailable historical revision.",
            "source_path": "sample.txt",
            "source_blob_hash": "b" * 40,
            "line_start": 1,
            "line_end": 1,
        }
        self.replace_register_with_observation(observation, repo)

        validator = self.validator(git_provenance=True, repo=repo)
        result, _ = self.run_validator(validator)

        self.assertEqual(result, 0)
        self.assertTrue(any("revision" in warning and "unavailable" in warning
                            for warning in validator.warnings))


if __name__ == "__main__":
    unittest.main()
