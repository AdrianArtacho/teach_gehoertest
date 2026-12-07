"""Musical invariants for generated harmony, rhythm, and student worksheets."""
import copy
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

from generate_chords import generate_chords, spelled_triad
from generate_rhythms import generate_rhythms, rebeam_rhythms
from make_arbeitsblatt import apply_mode
from musicxml_utils import note_pitch, parse_score, repair_ties, set_note_pitch

ROOT = Path(__file__).resolve().parents[1]
SEMITONES = dict(zip("CDEFGAB", (0, 2, 4, 5, 7, 9, 11)))


def load(section):
    return ET.parse(ROOT / "sibelius" / f"Hoeren_{section}.musicxml").getroot()


def midi(note):
    return 12 * (int(note.findtext("pitch/octave")) + 1) + SEMITONES[note.findtext("pitch/step")] + int(note.findtext("pitch/alter", "0"))


def cursor_bounds(measure):
    cursor = maximum = 0
    for el in measure:
        duration = int(el.findtext("duration", "0"))
        if el.tag == "backup":
            cursor -= duration
        elif el.tag == "forward" or (el.tag == "note" and el.find("chord") is None):
            cursor += duration
        if cursor < 0:
            raise AssertionError("Measure cursor moved before the bar")
        maximum = max(maximum, cursor)
    return cursor, maximum


def upper_groups(measure):
    groups = []
    for note in measure.findall("note"):
        if note.findtext("staff", "1") != "1":
            continue
        if note.find("chord") is None:
            groups.append([note])
        else:
            groups[-1].append(note)
    return groups


class ChordTests(unittest.TestCase):
    def test_every_event_has_requested_harmony_and_inversion(self):
        quality_intervals = {"maj": [0, 4, 7], "min": [0, 3, 7], "dim": [0, 3, 6], "aug": [0, 4, 8]}
        for quality, intervals in quality_intervals.items():
            for inversion, bass_degree in [("root", 0), ("first", 1), ("second", 2)]:
                with self.subTest(quality=quality, inversion=inversion):
                    root = load("chords")
                    original_bass = [ET.tostring(n) for n in root.findall('.//note') if n.findtext("staff") == "2"]
                    timing = [cursor_bounds(m) for m in root.findall(".//measure")]
                    self.assertEqual(generate_chords(root, [quality], inversion, seed=42), 30)
                    self.assertEqual(len(root.findall(".//note")), 120)
                    self.assertEqual(timing, [cursor_bounds(m) for m in root.findall(".//measure")])
                    self.assertEqual(original_bass, [ET.tostring(n) for n in root.findall('.//note') if n.findtext("staff") == "2"])
                    for measure in root.findall(".//measure"):
                        basses = [n for n in measure.findall("note") if n.findtext("staff") == "2"]
                        groups = upper_groups(measure)
                        self.assertEqual(len(groups), 6)
                        for notes, bass in zip(groups, basses):
                            self.assertEqual(len(notes), 3)
                            root_pc = (midi(bass) - intervals[bass_degree]) % 12
                            self.assertEqual({midi(n) % 12 for n in notes}, {(root_pc + i) % 12 for i in intervals})
                            self.assertEqual(midi(notes[0]) % 12, midi(bass) % 12)
                            self.assertEqual([midi(n) for n in notes], sorted(midi(n) for n in notes))
                            self.assertGreater(midi(notes[0]), midi(bass))
                            self.assertFalse(any(n.find("accidental") is not None for n in notes))

    def test_diminished_spelling_and_single_staff_prompt(self):
        self.assertEqual(spelled_triad(("F", 0, 4), "dim", "root"), [("F", 0, 4), ("A", -1, 4), ("C", -1, 5)])
        root = ET.fromstring('<score-partwise><part><measure><note><pitch><step>F</step><octave>4</octave></pitch><duration>4</duration><type>whole</type><staff>1</staff></note></measure></part></score-partwise>')
        generate_chords(root, ["dim"], "root", 1)
        self.assertEqual([note_pitch(n) for n in root.findall(".//note")], [("F", 0, 4), ("A", -1, 4), ("C", -1, 5)])
        apply_mode(root, "chords", "hide")
        self.assertEqual([n.get("print-object") for n in root.findall(".//note")], [None, "no", "no"])

    def test_determinism_and_invalid_options(self):
        a, b = load("chords"), load("chords")
        generate_chords(a, seed=42)
        generate_chords(b, seed=42)
        self.assertEqual(ET.tostring(a), ET.tostring(b))
        for triads, inversion in [([], "root"), (["oops"], "root"), (["maj"], "fourth")]:
            with self.assertRaises(ValueError):
                generate_chords(load("chords"), triads, inversion)


class RhythmTests(unittest.TestCase):
    def test_all_seeds_preserve_durations_and_never_tie_rests(self):
        original = load("rhythm")
        durations = [n.findtext("duration") for n in original.findall(".//note")]
        dots = [len(n.findall("dot")) for n in original.findall(".//note")]
        time_mods = [ET.tostring(n.find("time-modification")) if n.find("time-modification") is not None else None for n in original.findall(".//note")]
        timing = [cursor_bounds(m) for m in original.findall(".//measure")]
        for seed in range(100):
            with self.subTest(seed=seed):
                root = copy.deepcopy(original)
                self.assertEqual(generate_rhythms(root, seed=seed), 95)
                self.assertEqual(durations, [n.findtext("duration") for n in root.findall(".//note")])
                self.assertEqual(dots, [len(n.findall("dot")) for n in root.findall(".//note")])
                self.assertEqual(time_mods, [ET.tostring(n.find("time-modification")) if n.find("time-modification") is not None else None for n in root.findall(".//note")])
                self.assertEqual(timing, [cursor_bounds(m) for m in root.findall(".//measure")])
                self.assertFalse(root.findall(".//note[rest]/tie"))
                self.assertFalse(root.findall(".//note[rest]/notations/tied"))
                # A second repair must retain exactly the same tie graph.
                before = ET.tostring(root)
                repair_ties(root)
                self.assertEqual(before, ET.tostring(root))

    def test_probability_extremes_and_validation(self):
        for probability in [0, 1]:
            root = load("rhythm")
            generate_rhythms(root, probability, 42)
            self.assertEqual(len(root.findall(".//note[pitch]")), 95 * probability)
            self.assertEqual(len(root.findall(".//note[rest]")), 95 * (1 - probability))
        for invalid in [-1, 1.1, float("nan"), float("inf"), "0.7"]:
            with self.assertRaises(ValueError):
                generate_rhythms(load("rhythm"), invalid)

    def test_beams_express_simple_and_compound_beats(self):
        root = ET.fromstring('<score-partwise><part><measure><attributes><divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes></measure></part></score-partwise>')
        measure = root.find("part/measure")
        durations = [3, 1, 2, 2, 1, 1, 1, 1, 4]
        types = ["eighth", "16th", "eighth", "eighth", "16th", "16th", "16th", "16th", "quarter"]
        for duration, kind in zip(durations, types):
            note = ET.SubElement(measure, "note")
            set_note_pitch(note, "G", 0, 4)
            ET.SubElement(note, "duration").text = str(duration)
            ET.SubElement(note, "type").text = kind
        ET.SubElement(measure.findall("note")[0], "dot")
        rebeam_rhythms(root)
        self.assertEqual([n.findtext("beam[@number='1']") for n in measure.findall("note")],
                         ["begin", "end", "begin", "end", "begin", "continue", "continue", "end", None])
        self.assertEqual([n.findtext("beam[@number='2']") for n in measure.findall("note")],
                         [None, "backward hook", None, None, "begin", "continue", "continue", "end", None])
        # In 6/8 six eighth notes form two dotted-quarter groups.
        measure.find("attributes/time/beats").text = "6"
        measure.find("attributes/time/beat-type").text = "8"
        for note in list(measure.findall("note")):
            measure.remove(note)
        for _ in range(6):
            note = ET.SubElement(measure, "note")
            set_note_pitch(note, "G", 0, 4)
            ET.SubElement(note, "duration").text = "2"
            ET.SubElement(note, "type").text = "eighth"
        rebeam_rhythms(root)
        self.assertEqual([n.findtext("beam") for n in measure.findall("note")],
                         ["begin", "continue", "end", "begin", "continue", "end"])

    def test_broken_tie_removes_both_endpoints(self):
        root = load("rhythm")
        generate_rhythms(root, seed=42)
        measures = root.findall("part/measure")
        last = measures[8].findall("note")[8]
        first = measures[9].findall("note")[0]
        self.assertIsNotNone(last.find("rest"))
        self.assertFalse(last.findall("tie"))
        self.assertNotIn("stop", [tie.get("type") for tie in first.findall("tie")])


class WorksheetTests(unittest.TestCase):
    def test_hide_preserves_answers_and_timing(self):
        for section in ["scales", "intervals", "chords", "rhythm"]:
            root = load(section)
            pitches = [note_pitch(n) for n in root.findall(".//note")]
            durations = [n.findtext("duration") for n in root.findall(".//note")]
            mode = "rhythms" if section == "rhythm" else section
            apply_mode(root, mode, "hide")
            self.assertEqual(pitches, [note_pitch(n) for n in root.findall(".//note")])
            self.assertEqual(durations, [n.findtext("duration") for n in root.findall(".//note")])
            if section == "scales":
                self.assertEqual(sum(n.get("print-object") != "no" for n in root.findall(".//note")), 15)
            if section == "rhythm":
                self.assertTrue(all(n.get("print-object") == "no" for n in root.findall(".//note")))

    def test_hidden_new_rhythm_notes_have_no_musescore_flags(self):
        root = load("rhythm")
        generate_rhythms(root, note_prob=1, seed=42)
        self.assertTrue(any(note.find("stem") is None for note in root.findall(".//note[pitch]")))
        apply_mode(root, "rhythms", "hide")
        self.assertTrue(all(note.findtext("stem") == "none" for note in root.findall(".//note[pitch]")))

    def test_scale_worksheet_respects_custom_target_and_anchors(self):
        root = load("scales")
        first_measure = root.find("part/measure")
        extra = copy.deepcopy(first_measure.find("note"))
        extra.find("voice").text = "2"
        first_measure.append(extra)
        apply_mode(root, "scales", "hide", anchors=("first", "last"), target_voice="1")
        for measure in root.findall("part/measure"):
            targeted = [n for n in measure.findall("note") if n.findtext("voice", "1") == "1"]
            self.assertEqual(sum(n.get("print-object") != "no" for n in targeted), 2)
        self.assertNotEqual(extra.get("print-object"), "no")

    def test_delete_keeps_measure_cursors(self):
        for section in ["intervals", "chords"]:
            root = load(section)
            before = [cursor_bounds(m) for m in root.findall(".//measure")]
            apply_mode(root, section, "delete")
            self.assertEqual(before, [cursor_bounds(m) for m in root.findall(".//measure")])

    def test_rhythm_delete_preserves_dots_and_tuplets(self):
        root = load("rhythm")
        generate_rhythms(root, seed=42)
        dots = len(root.findall(".//dot"))
        tuplets = len(root.findall(".//time-modification"))
        durations = [n.findtext("duration") for n in root.findall(".//note")]
        apply_mode(root, "rhythms", "delete")
        self.assertEqual(len(root.findall(".//note[rest]")), 95)
        self.assertFalse(root.findall(".//pitch"))
        self.assertFalse(root.findall(".//tie"))
        self.assertEqual(len(root.findall(".//dot")), dots)
        self.assertEqual(len(root.findall(".//time-modification")), tuplets)
        self.assertEqual(durations, [n.findtext("duration") for n in root.findall(".//note")])

    def test_pitch_writer_orders_elements_and_clears_stale_glyph(self):
        note = ET.fromstring('<note><duration>1</duration><type>quarter</type><accidental>natural</accidental><rest/></note>')
        set_note_pitch(note, "G", 1, 3)
        self.assertEqual([e.tag for e in note], ["pitch", "duration", "type"])
        self.assertEqual([e.tag for e in note.find("pitch")], ["step", "alter", "octave"])
        self.assertIsNone(note.find("accidental"))

    def test_invalid_template_shape_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.musicxml"
            for xml in ['<wrong/>', '<score-partwise/>', '<score-partwise><part/></score-partwise>']:
                path.write_text(xml)
                with self.assertRaises(ValueError):
                    parse_score(path)


if __name__ == "__main__":
    unittest.main()
