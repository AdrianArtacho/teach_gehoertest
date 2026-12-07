"""End-to-end checks against the actual supplied templates and YAML profiles."""
import copy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

import yaml

ROOT = Path(__file__).resolve().parents[1]
SEMITONES = dict(zip("CDEFGAB", (0, 2, 4, 5, 7, 9, 11)))
INTERVALS = dict(zip(("m2", "M2", "m3", "M3", "P4", "TT", "P5", "m6", "M6", "m7", "M7", "P8"), range(1, 13)))


def midi(note):
    pitch = note.find("pitch")
    return 12 * (int(pitch.findtext("octave")) + 1) + SEMITONES[pitch.findtext("step")] + int(pitch.findtext("alter", "0"))


class CommandLineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.work = Path(cls.temp.name)
        cls.config = yaml.safe_load((ROOT / "uebungsblatt.yaml").read_text())
        cls.config["inputs"] = {key: str(ROOT / path) for key, path in cls.config["inputs"].items()}
        cls.generated = {}
        for profile in [None, *cls.config["profiles"]]:
            label = profile or "default"
            cfg = copy.deepcopy(cls.config)
            cfg["outdir"] = str(cls.work / label)
            path = cls.work / (label + ".yaml")
            path.write_text(yaml.safe_dump(cfg))
            command = [sys.executable, str(ROOT / "uebungsblatt_cli.py"), "--config", str(path)]
            if profile:
                command.extend(["--profile", profile])
            result = subprocess.run(command, cwd=cls.work, capture_output=True, text=True)
            if result.returncode:
                raise AssertionError(result.stdout + result.stderr)
            cls.generated[label] = Path(cfg["outdir"])

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def run_config(self, name, cfg, profile=None):
        path = self.work / (name + ".yaml")
        path.write_text(yaml.safe_dump(cfg))
        command = [sys.executable, str(ROOT / "uebungsblatt_cli.py"), "--config", str(path)]
        if profile:
            command.extend(["--profile", profile])
        return subprocess.run(command, cwd=self.work, capture_output=True, text=True)

    def test_all_profiles_generate_complete_valid_interval_sets(self):
        for label, directory in self.generated.items():
            with self.subTest(profile=label):
                self.assertEqual(len(list(directory.glob("*.musicxml"))), 8)
                settings = dict(self.config["intervals"])
                settings.update(self.config["profiles"].get(label, {}).get("intervals", {}))
                expected_direction = settings.get("position_tag", "auto").lower()
                if expected_direction == "auto":
                    expected_direction = settings["direction"]
                allowed_alters = {dict(natural=0, sharp=1, flat=-1)[tag] for tag in settings["accidental_tags"]}
                score = ET.parse(directory / "Hoeren_intervals.musicxml").getroot()
                count = 0
                for measure in score.findall("part/measure"):
                    bases = [n for n in measure.findall("note") if n.find("pitch") is not None and n.findtext("type") == "whole"]
                    targets = [n for n in measure.findall("note") if n.find("pitch") is not None and n.findtext("type") == "quarter"]
                    self.assertEqual(len(bases), len(targets))
                    for base, target in zip(bases, targets):
                        distance = midi(target) - midi(base)
                        self.assertIn(abs(distance), {INTERVALS[name] for name in settings["set"]})
                        if expected_direction != "both":
                            self.assertEqual(distance > 0, expected_direction == "up")
                        self.assertIn(int(target.findtext("pitch/alter", "0")), allowed_alters)
                        count += 1
                self.assertEqual(count, 40)

    def test_scale_profiles_have_real_quotas_and_distinct_solution_sheets(self):
        for label, directory in self.generated.items():
            with self.subTest(profile=label):
                solution = ET.parse(directory / "Hoeren_scales.musicxml").getroot()
                student = ET.parse(directory / "Hoeren_scales_arbeitsblatt.musicxml").getroot()
                expected = {"EC1": 18, "EC2": 36, "EC3": 60}.get(label, 18)
                notes = solution.findall(".//note[pitch]")
                self.assertEqual(sum(int(n.findtext("pitch/alter", "0")) != 0 for n in notes), expected)
                self.assertEqual(sum(n.get("print-object") != "no" for n in notes), 75)
                self.assertEqual(sum(n.get("print-object") != "no" for n in student.findall(".//note[pitch]")), 15)
                self.assertEqual([ET.tostring(n.find("pitch")) for n in notes],
                                 [ET.tostring(n.find("pitch")) for n in student.findall(".//note[pitch]")])

    def test_same_seed_reproduces_all_eight_files(self):
        directory = self.generated["default"]
        before = {p.name: p.read_bytes() for p in directory.glob("*.musicxml")}
        cfg = copy.deepcopy(self.config)
        cfg["outdir"] = str(directory)
        result = self.run_config("repeat", cfg)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(before, {p.name: p.read_bytes() for p in directory.glob("*.musicxml")})

    def test_chord_and_rhythm_options_reach_generators(self):
        outputs = []
        for label, triads, inversion, probability in [("options_a", ["maj"], "root", 1), ("options_b", ["dim"], "second", 0)]:
            cfg = copy.deepcopy(self.config)
            cfg["inputs"] = {key: cfg["inputs"][key] for key in ("chords", "rhythms")}
            cfg["outdir"] = str(self.work / label)
            cfg["chords"] = {"triads": triads, "inversion": inversion}
            cfg["rhythms"] = {"note_prob": probability}
            result = self.run_config(label, cfg)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            directory = Path(cfg["outdir"])
            rhythm = ET.parse(directory / "Hoeren_rhythm.musicxml").getroot()
            self.assertEqual(len(rhythm.findall(".//note[pitch]")), 95 if probability else 0)
            outputs.append((directory / "Hoeren_chords.musicxml").read_bytes())
        self.assertNotEqual(*outputs)

    def test_failed_generation_preserves_previous_and_unrelated_outputs(self):
        directory = self.work / "failure"
        directory.mkdir(exist_ok=True)
        sentinel = directory / "Hoeren_scales.musicxml"
        unrelated = directory / "my_score.musicxml"
        sentinel.write_text("previous complete output")
        unrelated.write_text("unrelated score")
        cfg = copy.deepcopy(self.config)
        cfg["outdir"] = str(directory)
        cfg["chords"]["triads"] = ["unknown"]
        result = self.run_config("failure", cfg)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(sentinel.read_text(), "previous complete output")
        self.assertEqual(unrelated.read_text(), "unrelated score")
        self.assertEqual(len(list(directory.iterdir())), 2)

    def test_unknown_profile_and_setting_fail_clearly(self):
        result = self.run_config("bad_profile", self.config, profile="EC_typo")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Unknown profile", result.stderr)
        cfg = copy.deepcopy(self.config)
        cfg["rhythms"]["note_probb"] = 0
        result = self.run_config("bad_setting", cfg)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("note_probb", result.stderr)

    def test_config_relative_paths_and_custom_scale_anchors(self):
        config_dir = self.work / "relative"
        config_dir.mkdir(exist_ok=True)
        template = self.work / "scale_template.musicxml"
        template.write_bytes((ROOT / "sibelius/Hoeren_scales.musicxml").read_bytes())
        config = {"outdir": "result", "seed": 42,
                  "inputs": {"scales": "../scale_template.musicxml"},
                  "scales": {"anchors": ["first", "last"], "alter_ratio": 0.3}}
        path = config_dir / "config.yaml"
        path.write_text(yaml.safe_dump(config))
        result = subprocess.run([sys.executable, str(ROOT / "uebungsblatt_cli.py"),
                                 "--config", str(path)], cwd=self.work, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        student = ET.parse(config_dir / "result/Hoeren_scales_arbeitsblatt.musicxml").getroot()
        self.assertEqual(sum(n.get("print-object") != "no" for n in student.findall(".//note[pitch]")), 10)


if __name__ == "__main__":
    unittest.main()
