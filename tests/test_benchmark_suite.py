"""Offline tests for benchmark orchestration safeguards."""

import json
import sys
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "scripts")
)

import benchmark_suite as suite


class BenchmarkSuiteTests(unittest.TestCase):

    def test_warm_statistics(self):
        result = suite.summarize([500, 100, 300, 200, 400])

        self.assertEqual(result["warm_min_ms"], 100)
        self.assertEqual(result["warm_median_ms"], 300)
        self.assertEqual(result["warm_max_ms"], 500)

    def test_invalid_timings(self):
        for values in (
            [],
            [1, 2, 3, 4],
            [1, 2, 3, 4, 5, 6],
            [1, 2, 3, 4, -1],
            [1, 2, 3, 4, float("nan")],
            [1, 2, 3, 4, float("inf")],
        ):
            with self.subTest(values=values):
                with self.assertRaises(ValueError):
                    suite.summarize(values)

    def test_evidence_overwrite_protection(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "evidence.json"

            suite.save(path, {"status": "original"})

            with self.assertRaises(FileExistsError):
                suite.save(path, {"status": "replacement"})

            self.assertEqual(
                json.loads(path.read_text()),
                {"status": "original"},
            )

    def test_append_only_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "runs.jsonl"

            suite.append(path, {"event": "started"})
            original = path.read_bytes()

            suite.append(path, {"event": "finished"})

            self.assertTrue(
                path.read_bytes().startswith(original)
            )

            records = [
                json.loads(line)
                for line in path.read_text().splitlines()
            ]

            self.assertEqual(len(records), 2)
            self.assertEqual(records[0]["event"], "started")
            self.assertEqual(records[1]["event"], "finished")

    def test_dirty_git_rejected(self):
        with patch.object(
            suite, "command", return_value=" M README.md"
        ):
            with self.assertRaisesRegex(
                RuntimeError, "not clean"
            ):
                suite.gate("healthtech_baseline", {})

    def test_changed_commit_rejected(self):
        with patch.object(
            suite, "command", side_effect=["", "changed"]
        ):
            with self.assertRaisesRegex(
                RuntimeError, "commit changed"
            ):
                suite.gate(
                    "healthtech_baseline",
                    {"commit": "original"},
                )

    def test_competing_session_rejected(self):
        with (
            patch.object(suite, "snapshot", return_value={}),
            patch.object(suite, "verify_configuration"),
            patch.object(suite, "psql", return_value="1"),
        ):
            with self.assertRaisesRegex(
                RuntimeError, "Competing sessions"
            ):
                suite.environment("healthtech_baseline")

    def test_failed_scenario_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            with patch.object(
                suite,
                "gate",
                side_effect=RuntimeError("Simulated failure"),
            ):
                with self.assertRaisesRegex(
                    RuntimeError, "Simulated failure"
                ):
                    suite.scenario(root, {}, 1, "q01", 1)

            folder = (
                root / "scenarios" /
                "factor1_q01" / "attempt_001"
            )

            self.assertTrue((folder / "failure.json").exists())
            self.assertFalse((folder / "summary.json").exists())

            failure = json.loads(
                (folder / "failure.json").read_text()
            )

            self.assertEqual(failure["status"], "incomplete")

            with self.assertRaises(FileExistsError):
                suite.scenario(root, {}, 1, "q01", 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
