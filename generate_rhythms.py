#!/usr/bin/env python3
"""Randomize rhythm note/rest choices while preserving durations and valid ties."""
import argparse
import math
import random
from musicxml_utils import (
    append_profile_credit, normalize_note_order, note_events, parse_score,
    repair_ties, set_note_pitch, set_note_rest, write_tree,
)


def rebeam_rhythms(root):
    """Explicit beat-aware beams; MusicXML import does not infer missing beams."""
    import xml.etree.ElementTree as ET
    from fractions import Fraction
    depths = {"eighth": 1, "16th": 2, "32nd": 3, "64th": 4,
              "128th": 5, "256th": 6, "512th": 7, "1024th": 8}
    for note in root.findall(".//note"):
        for beam in list(note.findall("beam")):
            note.remove(beam)
    def add_beam(note, level, text):
        ET.SubElement(note, "beam", {"number": str(level)}).text = text
    def beam_group(group):
        if len(group) < 2:
            return
        for i, event in enumerate(group):
            add_beam(event["note"], 1, "begin" if i == 0 else "end" if i == len(group) - 1 else "continue")
        for level in range(2, max(depths[e["note"].findtext("type")] for e in group) + 1):
            run = []
            def flush():
                if len(run) == 1:
                    index = run[0]
                    add_beam(group[index]["note"], level, "backward hook" if index == len(group) - 1 else "forward hook")
                elif run:
                    for j, index in enumerate(run):
                        add_beam(group[index]["note"], level, "begin" if j == 0 else "end" if j == len(run) - 1 else "continue")
                run.clear()
            for i, event in enumerate(group):
                if depths[event["note"].findtext("type")] >= level:
                    run.append(i)
                else:
                    flush()
            flush()
    for part in root.findall("part"):
        divisions, beats, beat_type = 1, 4, 4
        for measure in part.findall("measure"):
            divisions = int(measure.findtext("attributes/divisions", str(divisions)))
            time = measure.find("attributes/time")
            if time is not None and time.find("beats") is not None:
                beats = sum(int(n) for n in time.findtext("beats").split("+"))
                beat_type = int(time.findtext("beat-type"))
            beat_length = Fraction(divisions * 4, beat_type)
            if beat_type == 8 and beats % 3 == 0:
                beat_length *= 3
            voices = {}
            for event in note_events(measure):
                voices.setdefault((event["voice"], event["staff"]), []).append(event)
            for events in voices.values():
                group = []
                previous_end, previous_beat = None, None
                for event in sorted(events, key=lambda e: e["onset"]):
                    note = event["note"]
                    beat = event["onset"] // beat_length
                    eligible = note.find("pitch") is not None and note.findtext("type") in depths and note.find("grace") is None
                    if not eligible or event["onset"] != previous_end or beat != previous_beat:
                        beam_group(group)
                        group = []
                    if eligible:
                        group.append(event)
                    previous_end = event["onset"] + event["duration"]
                    previous_beat = beat
                beam_group(group)
    for note in root.findall(".//note"):
        normalize_note_order(note)


def generate_rhythms(root, note_prob=0.7, seed=None):
    if not isinstance(note_prob, (int, float)) or not math.isfinite(note_prob) or not 0 <= note_prob <= 1:
        raise ValueError("note_prob must be a number from 0 to 1")
    rng = random.Random(seed)
    changed = 0
    for part in root.findall("part"):
        for measure in part.findall("measure"):
            # This generator represents single pitches, not chord-rest mixtures.
            events = note_events(measure)
            if any(e["note"].find("chord") is not None for e in events):
                raise ValueError("Rhythm templates must not contain chord tones")
            for event in events:
                note = event["note"]
                if note.find("grace") is not None or event["duration"] <= 0:
                    raise ValueError("Rhythm slots must have a positive duration and cannot be grace notes")
                if rng.random() < note_prob:
                    if note.find("pitch") is None:
                        set_note_pitch(note, "G", 0, 4)
                else:
                    set_note_rest(note)
                note.attrib.pop("print-object", None)
                normalize_note_order(note)
                changed += 1
    if not changed:
        raise ValueError("No rhythm slots found in the template")
    repair_ties(root)
    rebeam_rhythms(root)
    return changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--note-prob", type=float, default=0.7)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--profile-name", default="")
    args = parser.parse_args()
    try:
        tree = parse_score(args.input)
        count = generate_rhythms(tree.getroot(), args.note_prob, args.seed)
        append_profile_credit(tree.getroot(), args.profile_name)
        write_tree(tree, args.output)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(f"Randomized {count} rhythm slots. Wrote {args.output}")


if __name__ == "__main__":
    main()
