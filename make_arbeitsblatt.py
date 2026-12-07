#!/usr/bin/env python3
"""Create student worksheets without corrupting timing or duration notation.

Hide retains playback and answer data. Delete removes interval/chord answers
while preserving the MusicXML cursor, or converts rhythm notes to valid rests.
"""
import argparse
import copy
import xml.etree.ElementTree as ET
from musicxml_utils import (
    normalize_note_order, note_events, parse_score, repair_ties, scale_anchor_notes,
    set_note_rest, write_tree,
)


def save(tree, path):
    write_tree(tree, path)


def _hide_note(note):
    note.set("print-object", "no")
    # Use only attributes supported by MusicXML. Beam/dot/tuplet elements do
    # not themselves support print-object; tuplets have explicit display flags.
    for tag in ("accidental", "notations", "lyric"):
        for child in note.findall(tag):
            child.set("print-object", "no")
    for beam in list(note.findall("beam")):
        note.remove(beam)
    if note.find("pitch") is not None and note.find("stem") is None:
        ET.SubElement(note, "stem").text = "none"
    for stem in note.findall("stem"):
        stem.text = "none"
    normalize_note_order(note)
    for tuplet in note.findall("notations/tuplet"):
        tuplet.set("bracket", "no")
        tuplet.set("show-number", "none")
        tuplet.set("show-type", "none")


def scales_hide(root, anchors=("first", "last", "apex"), target_voice=None, target_staff=None):
    changed = 0
    for part in root.findall("part"):
        for measure in part.findall("measure"):
            notes = [note for note in measure.findall("note") if note.find("pitch") is not None
                     and (target_voice is None or note.findtext("voice", "1") == str(target_voice))
                     and (target_staff is None or note.findtext("staff", "1") == str(target_staff))]
            selected_anchors = set(scale_anchor_notes(measure, kinds=anchors, notes=notes))
            for note in notes:
                if note in selected_anchors:
                    note.attrib.pop("print-object", None)
                else:
                    _hide_note(note)
                    changed += 1
    return changed


def scales_delete(root, **kwargs):
    # Scale listening worksheets need the complete phrase for playback.
    return scales_hide(root, **kwargs)


def intervals_hide(root):
    selected = [note for note in root.findall(".//note") if note.findtext("type", "").lower() == "quarter"]
    for note in selected:
        _hide_note(note)
    return len(selected)


def _delete_selected(measure, selected):
    """Remove answers while retaining every voice's original time cursor."""
    selected = set(selected)
    groups = []
    for event in note_events(measure):
        if event["note"].find("chord") is not None:
            groups[-1].append(event["note"])
        else:
            groups.append([event["note"]])
    for group in groups:
        leader = group[0]
        kept = [note for note in group if note not in selected]
        if leader in selected:
            if kept:
                for chord in list(kept[0].findall("chord")):
                    kept[0].remove(chord)
            elif leader.find("grace") is None:
                forward = ET.Element("forward")
                for tag in ("duration", "voice", "staff"):
                    child = leader.find(tag)
                    if child is not None:
                        forward.append(copy.deepcopy(child))
                measure.insert(list(measure).index(leader), forward)
        for note in group:
            if note in selected:
                measure.remove(note)
    return len(selected)


def intervals_delete(root):
    removed = 0
    for measure in root.findall("part/measure"):
        removed += _delete_selected(measure, [n for n in measure.findall("note") if n.findtext("type", "").lower() == "quarter"])
    repair_ties(root)
    return removed


def _chord_answers(part):
    multi_staff = any(int(n.findtext("staff", "1")) > 1 for n in part.findall(".//note"))
    return [n for n in part.findall(".//note") if
            (n.findtext("staff", "1") == "1" if multi_staff else n.find("chord") is not None)]


def chords_hide(root):
    selected = [note for part in root.findall("part") for note in _chord_answers(part)]
    for note in selected:
        _hide_note(note)
    return len(selected)


def chords_delete(root):
    removed = 0
    for part in root.findall("part"):
        selected = set(_chord_answers(part))
        for measure in part.findall("measure"):
            removed += _delete_selected(measure, [n for n in measure.findall("note") if n in selected])
    repair_ties(root)
    return removed


def rhythms_hide(root):
    notes = root.findall(".//note")
    for note in notes:
        _hide_note(note)
    return len(notes)


def rhythms_delete(root):
    changed = 0
    for measure in root.findall("part/measure"):
        # A chord is one rhythmic event: do not create simultaneous duplicate rests.
        for note in list(measure.findall("note")):
            if note.find("chord") is not None:
                measure.remove(note)
                changed += 1
                continue
            set_note_rest(note)
            for beam in list(note.findall("beam")):
                note.remove(beam)
            for notations in note.findall("notations"):
                # Tuplet notation expresses duration and must survive the conversion.
                for child in list(notations):
                    if child.tag != "tuplet":
                        notations.remove(child)
                if not len(notations):
                    note.remove(notations)
            normalize_note_order(note)
            changed += 1
    repair_ties(root)
    return changed


def apply_mode(root, page, action, **kwargs):
    modes = {
        "scales": (scales_hide, scales_delete),
        "intervals": (intervals_hide, intervals_delete),
        "chords": (chords_hide, chords_delete),
        "rhythms": (rhythms_hide, rhythms_delete),
    }
    if page not in modes or action not in ("hide", "delete"):
        raise ValueError("Unknown worksheet mode or action")
    return modes[page][action == "delete"](root, **kwargs) if page == "scales" else modes[page][action == "delete"](root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", required=True, choices=["scales", "intervals", "chords", "rhythms"])
    parser.add_argument("--action", default="hide", choices=["hide", "delete"])
    parser.add_argument("--anchors", default="first,last,apex")
    parser.add_argument("--target-voice")
    parser.add_argument("--target-staff")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        tree = parse_score(args.input)
        count = apply_mode(tree.getroot(), args.mode, args.action,
                           anchors=tuple(x.strip() for x in args.anchors.split(",") if x.strip()),
                           target_voice=args.target_voice, target_staff=args.target_staff)
        save(tree, args.output)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(f"Arbeitsblatt ({args.mode}, {args.action}): changed {count} elements. Wrote {args.output}")


if __name__ == "__main__":
    main()
