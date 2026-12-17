import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))

import dryrun
from dev_timing import DevelopmentTimingLog


class DevelopmentTimingLogTests(unittest.TestCase):
    def test_records_append_only_json_lines_with_elapsed_time(self):
        with tempfile.TemporaryDirectory(dir=PROJECT / "logs") as temp_dir:
            path = Path(temp_dir) / "timing.jsonl"
            logger = DevelopmentTimingLog(path, "run-123")
            logger.record("phase_started", job_id="sample.ps", phase="render")
            logger.record(
                "phase_completed",
                job_id="sample.ps",
                phase="render",
                elapsed_ns=1_250_000_000,
                status="success",
                details={"outputs": ["sample.png"]},
            )

            records = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual(len(records), 2)
            self.assertEqual(records[0]["run_id"], "run-123")
            self.assertEqual(records[0]["job_id"], "sample.ps")
            self.assertEqual(records[1]["elapsed_seconds"], 1.25)
            self.assertEqual(records[1]["details"]["outputs"], ["sample.png"])
            self.assertIsNotNone(datetime.fromisoformat(records[1]["timestamp"]).tzinfo)

    def test_ghostscript_phase_logs_elapsed_time_and_outputs(self):
        with tempfile.TemporaryDirectory(dir=PROJECT / "logs") as temp_dir:
            root = Path(temp_dir)
            logger = DevelopmentTimingLog(root / "timing.jsonl", "run-456")

            def fake_ghostscript(command, **kwargs):
                self.assertIn("timeout", kwargs)
                output_pattern = next(arg.split("=", 1)[1] for arg in command if arg.startswith("-sOutputFile="))
                Path(output_pattern.replace("%03d", "001")).write_bytes(b"png")
                return dryrun.subprocess.CompletedProcess(command, 0, b"", b"")

            with patch("dryrun.subprocess.run", side_effect=fake_ghostscript):
                success, error = dryrun.run_ghostscript(
                    root / "input.ps",
                    root / "sample_base",
                    150,
                    timing_log=logger,
                    job_id="sample.ps",
                    phase="baseline_render",
                )

            self.assertTrue(success)
            self.assertEqual(error, "")
            records = [json.loads(line) for line in (root / "timing.jsonl").read_text().splitlines()]
            self.assertEqual([record["event"] for record in records], ["phase_started", "phase_completed"])
            self.assertEqual(records[1]["job_id"], "sample.ps")
            self.assertEqual(records[1]["phase"], "baseline_render")
            self.assertEqual(records[1]["status"], "success")
            self.assertGreaterEqual(records[1]["elapsed_seconds"], 0)
            self.assertTrue(records[1]["details"]["outputs"][0].endswith("sample_base_001.png"))


if __name__ == "__main__":
    unittest.main()
