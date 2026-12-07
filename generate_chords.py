#!/usr/bin/env python3
"""Generate spelled triads for every template event, preserving bass prompts."""
import argparse
import random
from musicxml_utils import (
    SEMITONES, clone_note_as_chord_tone, note_events, note_pitch, parse_score,
    pitch_to_midi, repair_ties, set_note_pitch, write_tree, append_profile_credit,
)

TRIADS = {"maj": [0, 4, 7], "min": [0, 3, 7], "dim": [0, 3, 6], "aug": [0, 4, 8]}
INVERSIONS = {"root": 0, "first": 1, "second": 2}


def spelled_triad(bass, quality, inversion, reference_midi=None, separate_bass=False):
    """Infer a root from the given bass and return an ascending triad voicing.

    The bass is the root, third, or fifth according to inversion. An upper-staff
    voicing is octave-shifted near the template's original lower upper note.
    """
    step, alter, octave = bass
    index = INVERSIONS[inversion]
    semitones = TRIADS[quality]
    bass_midi = pitch_to_midi(step, alter, octave)
    root_index = octave * 7 + "CDEFGAB".index(step) - index * 2
    root_midi = bass_midi - semitones[index]
    result = []
    for i in range(index, index + 3):
        degree = i % 3
        diatonic = root_index + 2 * degree + 7 * (i // 3)
        tone_octave, tone_step_index = divmod(diatonic, 7)
        tone_step = "CDEFGAB"[tone_step_index]
        midi = root_midi + semitones[degree] + 12 * (i // 3)
        tone_alter = midi - pitch_to_midi(tone_step, 0, tone_octave)
        if abs(tone_alter) > 2:
            raise ValueError("Triad requires an accidental beyond a double sharp/flat")
        result.append((tone_step, tone_alter, tone_octave))
    shift = 0
    if separate_bass:
        shift = max(1, int((reference_midi - bass_midi + 6) // 12))
    return [(s, a, o + shift) for s, a, o in result]


def generate_chords(root, triads=("maj", "min", "dim"), inversion="random", seed=None):
    allowed = list(triads)
    if not allowed or any(quality not in TRIADS for quality in allowed):
        raise ValueError("Triads must be a non-empty subset of maj,min,dim,aug")
    if inversion not in (*INVERSIONS, "random"):
        raise ValueError("Inversion must be root, first, second, or random")
    rng = random.Random(seed)
    changed = 0
    for part in root.findall("part"):
        multi_staff = any(int(n.findtext("staff", "1")) > 1 for n in part.findall(".//note"))
        for measure in part.findall("measure"):
            events = note_events(measure)
            groups = []
            for event in events:
                if event["note"].find("chord") is not None:
                    groups[-1].append(event)
                else:
                    groups.append([event])
            for group in groups:
                first = group[0]
                note = first["note"]
                if note_pitch(note) is None or (multi_staff and first["staff"] != "1"):
                    continue
                if any(event["note"].find("grace") is not None or event["duration"] <= 0 for event in group):
                    raise ValueError("Chord events must have positive durations and cannot be grace notes")
                if any(note_pitch(event["note"]) is None for event in group):
                    raise ValueError("A chord event cannot mix pitched notes and rests")
                if any(event["duration"] != first["duration"] for event in group):
                    raise ValueError("Chord tones must have equal durations")
                if multi_staff:
                    bass_events = [e for e in events if e["staff"] != "1" and note_pitch(e["note"]) is not None
                                   and e["onset"] <= first["onset"] < e["onset"] + e["duration"]]
                    if not bass_events:
                        raise ValueError(f"Measure {measure.get('number', '?')}: upper chord has no sounding bass prompt")
                    bass = min((note_pitch(e["note"]) for e in bass_events), key=lambda p: pitch_to_midi(*p))
                else:
                    bass = min((note_pitch(e["note"]) for e in group), key=lambda p: pitch_to_midi(*p))
                reference = min(pitch_to_midi(*note_pitch(e["note"])) for e in group)
                choices = []
                for quality in allowed:
                    for inv in (INVERSIONS if inversion == "random" else [inversion]):
                        try:
                            pitches = spelled_triad(bass, quality, inv, reference, multi_staff)
                        except ValueError:
                            continue
                        choices.append(pitches)
                if not choices:
                    raise ValueError(f"Measure {measure.get('number', '?')}: no spellable chord satisfies the settings")
                pitches = rng.choice(choices)
                for event in group[1:]:
                    measure.remove(event["note"])
                for chord in list(note.findall("chord")):
                    note.remove(chord)
                set_note_pitch(note, *pitches[0])
                note.attrib.pop("print-object", None)
                index = list(measure).index(note)
                for offset, pitch in enumerate(pitches[1:], 1):
                    tone = clone_note_as_chord_tone(note)
                    set_note_pitch(tone, *pitch)
                    measure.insert(index + offset, tone)
                changed += 1
    if not changed:
        raise ValueError("No pitched chord events found in the template")
    repair_ties(root)
    return changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--triads", default="maj,min,dim")
    parser.add_argument("--inversion", default="random", choices=[*INVERSIONS, "random"])
    parser.add_argument("--seed", type=int)
    parser.add_argument("--profile-name", default="")
    args = parser.parse_args()
    try:
        tree = parse_score(args.input)
        count = generate_chords(tree.getroot(), [x.strip() for x in args.triads.split(",") if x.strip()], args.inversion, args.seed)
        append_profile_credit(tree.getroot(), args.profile_name)
        write_tree(tree, args.output)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(f"Generated {count} triads. Wrote {args.output}")


if __name__ == "__main__":
    main()
