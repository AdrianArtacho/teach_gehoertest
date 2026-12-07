#!/usr/bin/env python3
"""Generate a visible scale answer score with a controlled accidental quota."""
import argparse
import math
import random
import re
import xml.etree.ElementTree as ET

from musicxml_utils import normalize_note_order, parse_score, scale_anchor_notes, set_note_pitch, write_tree
from generate_intervals import append_profile_to_credit_words

TAG2ALTER = {'natural': 0, 'sharp': 1, 'flat': -1}
STEP_TO_INDEX = {step: i for i, step in enumerate('CDEFGAB')}
NAT_SEMITONES = [0, 2, 4, 5, 7, 9, 11]


def parse_csv_list(value):
    return [item.strip() for item in value.split(',') if item.strip()] if value else []


def is_pitched_note(note):
    return note.find('pitch') is not None


def is_visible(note):
    return note.get('print-object', '').strip().lower() != 'no'


def set_visible(note, yes=True):
    if yes:
        note.attrib.pop('print-object', None)
    else:
        note.set('print-object', 'no')


def get_step_oct_alter(note):
    pitch = note.find('pitch')
    if pitch is None:
        return None
    step = (pitch.findtext('step') or '').upper()
    try:
        octave = int(pitch.findtext('octave', ''))
        alter = float(pitch.findtext('alter', '0'))
    except ValueError as exc:
        raise ValueError('Scale pitches need a valid step, octave and integral alteration.') from exc
    if step not in STEP_TO_INDEX or not 0 <= octave <= 9 or not alter.is_integer():
        raise ValueError('Scale templates require pitches C–B, octave 0–9, and integral alterations.')
    return step, octave, int(alter)


def midi_of(step, octave, alter):
    return NAT_SEMITONES[STEP_TO_INDEX[step]] + 12 * (octave + 1) + alter


def midi_of_note(note):
    pitch = get_step_oct_alter(note)
    return midi_of(*pitch) if pitch else -999


def set_alter(note, value):
    pitch = get_step_oct_alter(note)
    if pitch:
        set_note_pitch(note, pitch[0], value, pitch[1])


def clear_explicit_accidental(note):
    for accidental in list(note.findall('accidental')):
        note.remove(accidental)


def bool_option(value):
    value = str(value).strip().lower()
    if value not in ('true', 'false', '1', '0', 'yes', 'no', 'y', 'n'):
        raise ValueError('Boolean options must be true or false.')
    return value in ('true', '1', 'yes', 'y')


def hide_scale_articulations(root):
    """Hide articulation notation with the MusicXML-supported container flag."""
    for note in root.findall('.//note'):
        for notations in list(note.findall('notations')):
            articulations = notations.findall('articulations')
            if not articulations:
                continue
            for articulations_group in articulations:
                for element in articulations_group.iter():
                    element.attrib.pop('print-object', None)
            if all(element.tag in ('articulations', 'footnote', 'level') for element in notations):
                notations.set('print-object', 'no')
            else:
                hidden = ET.SubElement(note, 'notations', {'print-object': 'no'})
                for articulations_group in articulations:
                    notations.remove(articulations_group)
                    hidden.append(articulations_group)
        normalize_note_order(note)


def generate_scales(root, *, accidental_tags=None, placeholders=None, alter_count=None,
                    alter_ratio=None, anchors=('first', 'last', 'apex'),
                    force_anchors_natural=True, hide_articulations=True,
                    target_voice=None, target_staff=None, seed=None, profile_name=''):
    tags = list(dict.fromkeys(TAG2ALTER if accidental_tags is None else accidental_tags))
    placeholders = set(placeholders or ())
    kinds = tuple(dict.fromkeys(anchors))
    if not tags or any(tag not in TAG2ALTER for tag in tags):
        raise ValueError('Accidental tags must contain natural, sharp and/or flat.')
    if any(not re.fullmatch(r'[A-G][0-9]', pitch) for pitch in placeholders):
        raise ValueError('Placeholders must be note names such as E4 or F5.')
    if not kinds or any(kind not in ('first', 'last', 'apex') for kind in kinds):
        raise ValueError('Anchors must contain first, last and/or apex.')
    if alter_count is not None and (isinstance(alter_count, bool) or not isinstance(alter_count, int) or alter_count < 0):
        raise ValueError('alter-count must be a nonnegative integer.')
    if alter_ratio is not None and (not math.isfinite(alter_ratio) or not 0 <= alter_ratio <= 1):
        raise ValueError('alter-ratio must be between 0 and 1.')
    if target_voice is not None and not str(target_voice).strip():
        raise ValueError('target-voice cannot be empty.')
    if target_staff is not None and (not str(target_staff).isdigit() or int(target_staff) < 1):
        raise ValueError('target-staff must be a positive staff number.')

    all_notes = root.findall('.//note[pitch]')
    for note in all_notes:
        get_step_oct_alter(note)

    def matches(note):
        return ((target_voice is None or note.findtext('voice', '1') == str(target_voice))
                and (target_staff is None or note.findtext('staff', '1') == str(target_staff)))

    targeted = [note for note in all_notes if matches(note)]
    if not targeted:
        raise ValueError('Scale template contains no pitched notes matching the selected voice/staff.')
    anchor_notes = []
    for measure in root.findall('part/measure'):
        notes = [note for note in measure.findall('note') if is_pitched_note(note) and matches(note)]
        anchor_notes.extend(scale_anchor_notes(measure, kinds=kinds, notes=notes))
    anchor_ids = {id(note) for note in anchor_notes}
    pool = []
    for note in targeted:
        step, octave, _ = get_step_oct_alter(note)
        if id(note) not in anchor_ids and (not placeholders or f'{step}{octave}' in placeholders):
            pool.append(note)
    if not pool:
        raise ValueError('No eligible scale notes remain after anchors and placeholder/voice/staff filters. Remove the placeholder restriction or use a template with non-anchor notes.')

    nonzero_alters = [TAG2ALTER[tag] for tag in tags if TAG2ALTER[tag] != 0]
    if alter_count is not None:
        count = alter_count
    elif alter_ratio is not None:
        count = math.floor(alter_ratio * len(pool) + 0.5)
    else:
        count = len(pool) if nonzero_alters else 0
    if count > len(pool):
        raise ValueError(f'alter-count {count} exceeds the {len(pool)} eligible scale notes.')
    if count and not nonzero_alters:
        raise ValueError('A positive alteration quota requires sharp and/or flat; natural-only requires a zero quota.')

    rng = random.Random(seed)
    selected = set(rng.sample(pool, count))
    # The answer score is visible. Worksheet generation hides non-anchors later.
    for note in all_notes:
        set_visible(note)
    if force_anchors_natural:
        for note in anchor_notes:
            set_alter(note, 0)
    for note in pool:
        set_alter(note, rng.choice(nonzero_alters) if note in selected else 0)
    if hide_articulations:
        hide_scale_articulations(root)
    if profile_name:
        append_profile_to_credit_words(root, profile_name)
    actual = sum(get_step_oct_alter(note)[2] != 0 for note in pool)
    if actual != count:
        raise ValueError('Generated scale failed the requested accidental quota.')
    return {'anchors': len(anchor_notes), 'eligible': len(pool), 'altered': actual}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--accidental-tags', default=None,
                        help='natural, sharp and/or flat. Quotas count nonzero accidentals.')
    parser.add_argument('--accidentals', default=None, help='Legacy alias for --accidental-tags.')
    parser.add_argument('--alter-count', type=int, help='Exact number of eligible notes with a nonzero accidental.')
    parser.add_argument('--alter-ratio', type=float, help='Fraction of eligible notes with a nonzero accidental; count takes precedence.')
    parser.add_argument('--placeholders', default='', help='Optional non-anchor note names; empty selects all non-anchors.')
    parser.add_argument('--anchors', default='first,last,apex')
    parser.add_argument('--force-anchors-natural', default='true')
    parser.add_argument('--hide-articulations', default='true')
    parser.add_argument('--target-voice')
    parser.add_argument('--target-staff')
    parser.add_argument('--profile-name', default='')
    parser.add_argument('--seed', type=int)
    args = parser.parse_args()
    try:
        if args.accidental_tags is not None and args.accidentals is not None:
            raise ValueError('Use either --accidental-tags or --accidentals, not both.')
        tag_text = args.accidental_tags if args.accidental_tags is not None else args.accidentals
        tree = parse_score(args.input)
        result = generate_scales(tree.getroot(), accidental_tags=parse_csv_list(tag_text) if tag_text is not None else None,
                                 placeholders=parse_csv_list(args.placeholders), alter_count=args.alter_count,
                                 alter_ratio=args.alter_ratio, anchors=parse_csv_list(args.anchors),
                                 force_anchors_natural=bool_option(args.force_anchors_natural),
                                 hide_articulations=bool_option(args.hide_articulations),
                                 target_voice=args.target_voice, target_staff=args.target_staff,
                                 seed=args.seed, profile_name=args.profile_name)
        write_tree(tree, args.output)
    except (ValueError, ET.ParseError, OSError) as exc:
        parser.error(str(exc))
    print(f'Scales: protected {result["anchors"]} anchors; altered {result["altered"]} / {result["eligible"]} eligible notes. Visible answer score written to {args.output}')


if __name__ == '__main__':
    main()
