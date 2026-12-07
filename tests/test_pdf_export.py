"""PDF output, failure preservation, converter selection, and bundle ordering."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from pypdf import PdfReader, PdfWriter
import yaml

from pdf_export import (
    PdfExportError, PdfOptions, export_pdfs, find_musescore, pdf_options, validate_pdf,
)
from uebungsblatt_cli import generate

ROOT = Path(__file__).resolve().parents[1]


def write_pdf(path, widths):
    writer = PdfWriter()
    for width in widths:
        writer.add_blank_page(width=width, height=800)
    with Path(path).open("wb") as target:
        writer.write(target)
    writer.close()


class PdfConfigurationTests(unittest.TestCase):
    def test_cli_overrides_yaml_and_yaml_paths_are_config_relative(self):
        base = Path("/tmp/config-area")
        configured = pdf_options({"enabled": True, "combine": False, "musescore": "bin/mscore", "timeout": 9}, base)
        self.assertTrue(configured.enabled)
        self.assertFalse(configured.combine)
        self.assertEqual(configured.musescore, str((base / "bin/mscore").resolve()))
        override = pdf_options({"enabled": True, "musescore": "missing"}, base, enabled=False, musescore="another-command")
        self.assertFalse(override.enabled)
        self.assertEqual(override.musescore, "another-command")
        self.assertFalse(pdf_options({}, base).enabled)

    def test_invalid_settings_are_rejected(self):
        for value in [True, {"enabled": "true"}, {"combine": 1}, {"timeout": 0},
                      {"timeout": float("inf")}, {"timeout": True}, {"musescore": ""},
                      {"typo": True}]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                pdf_options(value, ROOT)

    def test_explicit_converter_and_environment_override(self):
        with patch("pdf_export.shutil.which", side_effect=lambda name: "/tools/musescore" if name == "custom-mscore" else None):
            self.assertEqual(find_musescore("custom-mscore"), "/tools/musescore")
            with patch.dict(os.environ, {"MUSESCORE_PATH": "custom-mscore"}):
                self.assertEqual(find_musescore(), "/tools/musescore")
            with self.assertRaisesRegex(PdfExportError, "not found"):
                find_musescore("not-a-command")

    def test_missing_converter_has_actionable_error(self):
        with patch.dict(os.environ, {}, clear=True), patch("pdf_export.sys.platform", "linux"), patch("pdf_export.shutil.which", return_value=None):
            with self.assertRaisesRegex(PdfExportError, "--musescore"):
                find_musescore()


class PdfExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.inputs = []
        for section in ("scales", "intervals", "chords", "rhythm"):
            for suffix in ("", "_arbeitsblatt"):
                path = self.directory / f"Hoeren_{section}{suffix}.musicxml"
                path.write_text("<score-partwise/>")
                self.inputs.append(path)

    def tearDown(self):
        self.temp.cleanup()

    def fake_converter(self, command, **kwargs):
        self.assertEqual(command[1], "-j")
        self.assertNotIn("shell", kwargs)
        jobs = json.loads(Path(command[2]).read_text())
        for index, job in enumerate(jobs):
            self.assertTrue(Path(job["in"]).is_file())
            # Two pages per section file prove that bundles keep all pages, in order.
            write_pdf(job["out"], [200 + index * 10, 201 + index * 10])
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    def test_export_and_combined_page_order(self):
        with patch("pdf_export.find_musescore", return_value="/tools/mscore"), patch("pdf_export.subprocess.run", side_effect=self.fake_converter):
            files = export_pdfs(self.inputs, PdfOptions(enabled=True))
        self.assertEqual(len(files), 10)
        self.assertEqual([validate_pdf(path) for path in files[:8]], [2] * 8)
        solutions = PdfReader(str(self.directory / "Hoeren_loesungen.pdf"))
        students = PdfReader(str(self.directory / "Hoeren_arbeitsblatt.pdf"))
        self.assertEqual([int(page.mediabox.width) for page in solutions.pages], [200, 201, 220, 221, 240, 241, 260, 261])
        self.assertEqual([int(page.mediabox.width) for page in students.pages], [210, 211, 230, 231, 250, 251, 270, 271])

    def test_export_can_skip_combined_files(self):
        with patch("pdf_export.find_musescore", return_value="/tools/mscore"), patch("pdf_export.subprocess.run", side_effect=self.fake_converter):
            files = export_pdfs(self.inputs[:2], PdfOptions(enabled=True, combine=False))
        self.assertEqual([path.name for path in files], ["Hoeren_scales.pdf", "Hoeren_scales_arbeitsblatt.pdf"])
        self.assertFalse((self.directory / "Hoeren_loesungen.pdf").exists())

    def test_disabled_export_does_not_need_converter_or_pdf_dependency(self):
        with patch("pdf_export._pdf_library", side_effect=AssertionError("must not import PDF library")), patch("pdf_export.find_musescore", side_effect=AssertionError("must not find converter")):
            self.assertEqual(export_pdfs(self.inputs, PdfOptions()), [])

    def test_converter_failure_timeout_and_missing_output_are_rejected(self):
        cases = [
            (subprocess.CompletedProcess([], 3, stdout="", stderr="bad score"), "exit 3"),
            (subprocess.TimeoutExpired(["mscore"], 2), "timed out"),
            (subprocess.CompletedProcess([], 0, stdout="", stderr=""), "missing or empty"),
        ]
        for outcome, message in cases:
            with self.subTest(message=message), patch("pdf_export.find_musescore", return_value="/tools/mscore"), patch("pdf_export.subprocess.run") as run:
                if isinstance(outcome, Exception):
                    run.side_effect = outcome
                else:
                    run.return_value = outcome
                with self.assertRaisesRegex(PdfExportError, message):
                    export_pdfs(self.inputs, PdfOptions(enabled=True, timeout=2))

    def test_corrupt_and_pageless_pdfs_are_rejected(self):
        path = self.directory / "invalid.pdf"
        for content in [b"not a PDF at all", b"%PDF-1.7\ntruncated"]:
            with self.subTest(content=content), self.assertRaises(PdfExportError):
                path.write_bytes(content)
                validate_pdf(path)
        write_pdf(path, [])
        with self.assertRaisesRegex(PdfExportError, "no pages"):
            validate_pdf(path)


class PdfPipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.config = {
            "outdir": "result", "seed": 42,
            "inputs": {"scales": str(ROOT / "sibelius/Hoeren_scales.musicxml")},
            "scales": {"alter_ratio": 0.3},
            "pdf": {"enabled": True, "combine": True},
        }
        self.config_path = self.directory / "config.yaml"
        self.config_path.write_text(yaml.safe_dump(self.config))

    def tearDown(self):
        self.temp.cleanup()

    def test_pdf_failure_keeps_previous_xml_pdf_and_unrelated_files(self):
        output = self.directory / "result"
        output.mkdir()
        originals = {"Hoeren_scales.musicxml": b"prior XML", "Hoeren_scales.pdf": b"prior PDF",
                     "Hoeren_arbeitsblatt.pdf": b"prior bundle", "keep.txt": b"user file"}
        for name, content in originals.items():
            (output / name).write_bytes(content)
        with patch("uebungsblatt_cli.export_pdfs", side_effect=PdfExportError("broken renderer")):
            with self.assertRaisesRegex(PdfExportError, "broken renderer"):
                generate(self.config_path)
        self.assertEqual({p.name: p.read_bytes() for p in output.iterdir()}, originals)

    def test_successful_pipeline_publishes_all_requested_outputs(self):
        def fake_export(paths, options):
            self.assertTrue(options.enabled)
            self.assertEqual(len(paths), 2)
            outputs = [path.with_suffix(".pdf") for path in paths]
            outputs += [paths[0].parent / name for name in ("Hoeren_arbeitsblatt.pdf", "Hoeren_loesungen.pdf")]
            for output in outputs:
                write_pdf(output, [600])
            return outputs
        with patch("uebungsblatt_cli.export_pdfs", side_effect=fake_export):
            outputs = generate(self.config_path)
        self.assertEqual(len(outputs), 6)
        self.assertTrue(all(path.is_file() for path in outputs))
        self.assertEqual(len(list((self.directory / "result").glob("*.pdf"))), 4)

    def test_no_pdf_cli_flag_overrides_yaml_without_musescore(self):
        command = [sys.executable, str(ROOT / "uebungsblatt_cli.py"), "--config", str(self.config_path), "--no-pdf", "--musescore", "definitely-missing"]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(list((self.directory / "result").glob("*.musicxml"))), 2)
        self.assertFalse(list((self.directory / "result").glob("*.pdf")))

    def test_xml_only_invalidates_selected_pdfs_and_bundles(self):
        output = self.directory / "result"
        output.mkdir()
        stale = ("Hoeren_scales.pdf", "Hoeren_scales_arbeitsblatt.pdf",
                 "Hoeren_arbeitsblatt.pdf", "Hoeren_loesungen.pdf")
        retained = {"Hoeren_intervals.pdf": b"other section", "custom.pdf": b"user PDF"}
        for name in stale:
            (output / name).write_bytes(b"old score")
        for name, content in retained.items():
            (output / name).write_bytes(content)
        files = generate(self.config_path, pdf=False)
        self.assertEqual(len(files), 2)
        self.assertTrue(all(not (output / name).exists() for name in stale))
        for name, content in retained.items():
            self.assertEqual((output / name).read_bytes(), content)

    def test_uncombined_export_invalidates_old_bundles(self):
        output = self.directory / "result"
        output.mkdir()
        for name in ("Hoeren_arbeitsblatt.pdf", "Hoeren_loesungen.pdf"):
            (output / name).write_bytes(b"old bundle")
        self.config["pdf"]["combine"] = False
        self.config_path.write_text(yaml.safe_dump(self.config))

        def fake_export(paths, options):
            self.assertFalse(options.combine)
            pdfs = [path.with_suffix(".pdf") for path in paths]
            for path in pdfs:
                write_pdf(path, [600])
            return pdfs

        with patch("uebungsblatt_cli.export_pdfs", side_effect=fake_export):
            files = generate(self.config_path)
        self.assertEqual(len(files), 4)
        self.assertEqual({path.name for path in output.glob("*.pdf")},
                         {"Hoeren_scales.pdf", "Hoeren_scales_arbeitsblatt.pdf"})


if __name__ == "__main__":
    unittest.main()
