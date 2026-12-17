import sys
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))

from metadata import extract_metadata, parse_dsc_for, parse_job_attributes


class MetadataTests(unittest.TestCase):
    defaults = {"user_id": "unknown", "computer_name": "UNKNOWN-PC"}

    def test_extracts_candidate_values_from_pjl(self):
        data = (
            b"\x1b%-12345X@PJL SET JOBATTR=\"JobAcct1=royhu\"\r\n"
            b"@PJL SET JOBATTR=\"JobAcct2=LABR01\"\r\n"
            b"@PJL SET JOBATTR=\"JobAcct3=LABR01\"\r\n"
            b"%!PS-Adobe-3.0\r\n%%For: other-user\r\n%%EndComments\r\n"
        )
        metadata = extract_metadata(data, self.defaults)
        self.assertEqual(metadata.user_id, "royhu")
        self.assertEqual(metadata.computer_name, "LABR01")
        self.assertEqual(metadata.user_source, "PJL JobAcct1")
        self.assertEqual(metadata.computer_source, "PJL JobAcct2/JobAcct3")
        self.assertEqual(metadata.warnings, ())

    def test_uses_jobacct3_when_jobacct2_is_missing(self):
        data = b'@PJL SET JOBATTR="JobAcct3=LABR01"\r\n%!PS-Adobe-3.0\r\n'
        metadata = extract_metadata(data, self.defaults)
        self.assertEqual(metadata.computer_name, "LABR01")
        self.assertEqual(metadata.computer_source, "PJL JobAcct3")

    def test_conflicting_computer_candidates_fall_back_with_warning(self):
        data = (
            b'@PJL SET JOBATTR="JobAcct2=LABR01"\r\n'
            b'@PJL SET JOBATTR="JobAcct3=LABR02"\r\n'
            b"%!PS-Adobe-3.0\r\n%%For: royhu\r\n"
        )
        metadata = extract_metadata(data, self.defaults)
        self.assertEqual(metadata.computer_name, "UNKNOWN-PC")
        self.assertEqual(metadata.user_id, "royhu")
        self.assertEqual(len(metadata.warnings), 1)

    def test_falls_back_to_dsc_for_then_defaults(self):
        dsc_data = b"%!PS-Adobe-3.0\r\n%%For: royhu\r\n%%EndComments\r\n"
        metadata = extract_metadata(dsc_data, self.defaults)
        self.assertEqual(metadata.user_id, "royhu")
        self.assertEqual(metadata.user_source, "DSC %%For")
        self.assertEqual(metadata.computer_name, "UNKNOWN-PC")

        empty_data = b"%!PS-Adobe-3.0\r\n%%EndComments\r\n"
        metadata = extract_metadata(empty_data, self.defaults)
        self.assertEqual(metadata.user_id, "unknown")
        self.assertEqual(metadata.computer_name, "UNKNOWN-PC")

    def test_does_not_read_job_attributes_from_postscript_body(self):
        data = (
            b"%!PS-Adobe-3.0\r\n%%EndComments\r\n"
            b'@PJL SET JOBATTR="JobAcct1=not-a-header-value"\r\n'
        )
        self.assertEqual(parse_job_attributes(data), {})

    def test_parsers_match_the_existing_sample_files(self):
        data = (PROJECT / "samples" / "powerpoint_color.ps").read_bytes()
        attrs = parse_job_attributes(data)
        self.assertEqual(attrs["JobAcct1"], "royhu")
        self.assertEqual(attrs["JobAcct2"], "LABR01")
        self.assertEqual(attrs["JobAcct3"], "LABR01")
        self.assertEqual(parse_dsc_for(data), "royhu")

    def test_candidate_values_are_consistent_across_current_samples(self):
        samples = sorted((PROJECT / "samples").glob("*.ps"))
        self.assertEqual(len(samples), 10)
        for sample in samples:
            with self.subTest(sample=sample.name):
                result = extract_metadata(sample.read_bytes(), self.defaults)
                self.assertEqual(result.user_id, "royhu")
                self.assertEqual(result.computer_name, "LABR01")


if __name__ == "__main__":
    unittest.main()
