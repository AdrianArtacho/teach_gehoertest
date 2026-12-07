#!/usr/bin/env python3
"""Generate and validate notated interval exercises from whole/quarter pairs."""
import argparse
import random
import xml.etree.ElementTree as ET

from musicxml_utils import parse_score, set_note_pitch, write_tree

STEP_TO_INDEX = {step: i for i, step in enumerate('CDEFGAB')}
INDEX_TO_STEP = {i: step for step, i in STEP_TO_INDEX.items()}
NAT_SEMITONES = [0, 2, 4, 5, 7, 9, 11]
INTERVAL_TABLE = {
    'm2': (1, 1), 'M2': (1, 2), 'm3': (2, 3), 'M3': (2, 4),
    'P4': (3, 5), 'TT': (4, 6), 'P5': (4, 7), 'm6': (5, 8),
    'M6': (5, 9), 'm7': (6, 10), 'M7': (6, 11), 'P8': (7, 12),
}
TAG_TO_ALTER = {'natural': 0, 'sharp': 1, 'flat': -1}


def parse_csv_list(value):
    return [item.strip() for item in value.split(',') if item.strip()] if value else []


def note_is_pitched(note):
    return note.find('pitch') is not None


def get_pitch(note):
    pitch = note.find('pitch')
    if pitch is None:
        return None
    step = (pitch.findtext('step') or '').upper()
    try:
        octave = int(pitch.findtext('octave', ''))
        alter = float(pitch.findtext('alter', '0'))
    except ValueError as exc:
        raise ValueError('Every pitched note needs a valid step, octave and integral alteration.') from exc
    if step not in STEP_TO_INDEX or not alter.is_integer() or not 0 <= octave <= 9:
        raise ValueError('Interval templates require pitches C–B, octave 0–9, and integral alterations.')
    return step, octave, int(alter)


def set_pitch(note, step, octave, alter):
    set_note_pitch(note, step, alter, octave)


def clear_explicit_accidental(note):
    for accidental in list(note.findall('accidental')):
        note.remove(accidental)


def midi_of(step, octave, alter):
    return NAT_SEMITONES[STEP_TO_INDEX[step]] + 12 * (octave + 1) + alter


def diatonic_advance(step, octave, diatonic_steps, direction):
    offset = -diatonic_steps if direction == 'down' else diatonic_steps
    wraps, index = divmod(STEP_TO_INDEX[step] + offset, 7)
    return INDEX_TO_STEP[index], octave + wraps


def required_alter_for_interval(base_step, base_oct, base_alter, ivl_name, direction):
    steps, semitones = INTERVAL_TABLE[ivl_name]
    target_midi = midi_of(base_step, base_oct, base_alter) + (semitones if direction == 'up' else -semitones)
    step, octave = diatonic_advance(base_step, base_oct, steps, direction)
    alter = target_midi - midi_of(step, octave, 0)
    if not -2 <= alter <= 2 or not 0 <= octave <= 9:
        return None, None, None
    return step, octave, alter


def duration_val(note):
    text = note.findtext('duration')
    if text is None and note.find('grace') is not None:
        return 0
    try:
        value = int(text)
    except (TypeError, ValueError) as exc:
        raise ValueError('Interval template notes and timing elements need integral durations.') from exc
    if value <= 0:
        raise ValueError('Interval template durations must be positive.')
    return value


def note_type(note):
    return (note.findtext('type') or '').strip().lower()


def voice_id(note):
    return (note.findtext('voice') or '1').strip()


def collect_events_by_measure(part):
    measures = []
    for measure in part.findall('measure'):
        events, time, previous_onset = [], 0, 0
        for element in measure:
            if element.tag == 'note':
                duration = duration_val(element)
                chord_tone = element.find('chord') is not None
                onset = previous_onset if chord_tone else time
                events.append({'note': element, 'onset': onset, 'dur': duration,
                               'type': note_type(element), 'voice': voice_id(element),
                               'pitch': get_pitch(element)})
                if not chord_tone:
                    previous_onset = time
                    time += duration
            elif element.tag in ('forward', 'backup'):
                time += duration_val(element) * (-1 if element.tag == 'backup' else 1)
                if time < 0:
                    raise ValueError(f'Measure {measure.get("number", "?")} rewinds before its start.')
        measures.append(events)
    return measures


def pair_whole_with_quarter(measure_events):
    """Require unambiguous simultaneous pairs in separate voices."""
    bases = [event for event in measure_events if event['type'] == 'whole' and event['pitch']]
    targets = [event for event in measure_events if event['type'] == 'quarter' and event['pitch']]
    pairs, used = [], set()
    for base in bases:
        candidates = [target for target in targets
                      if target['onset'] == base['onset'] and target['voice'] != base['voice']
                      and id(target['note']) not in used]
        if len(candidates) != 1:
            raise ValueError(f'Expected one quarter-note target in a different voice at onset {base["onset"]}; found {len(candidates)}.')
        target = candidates[0]
        used.add(id(target['note']))
        pairs.append((base, target))
    if len(used) != len(targets):
        raise ValueError('Template contains quarter-note targets without a simultaneous whole-note base.')
    return pairs


def append_profile_to_credit_words(root, profile_name):
    profile = profile_name.strip()
    if not profile:
        return 0
    credit_words = root.find('credit/credit-words')
    if credit_words is None:
        credit = ET.Element('credit', {'page': '1'})
        credit_words = ET.SubElement(credit, 'credit-words')
        children = list(root)
        position = next((i for i, child in enumerate(children) if child.tag in ('part-list', 'part')), len(children))
        root.insert(position, credit)
    base = (credit_words.text or 'Hören und Notieren').split(' (Profile:')[0].strip()
    credit_words.text = f'{base} (Profile: {profile})'
    return 1


def generate_intervals(root, *, interval_set=None, direction='both', position_tag='auto',
                       accidental_tags=None, on_unsatisfiable='adjust-base', seed=None,
                       profile_name=''):
    intervals = list(dict.fromkeys(INTERVAL_TABLE if interval_set is None else interval_set))
    tags = list(dict.fromkeys(TAG_TO_ALTER if accidental_tags is None else accidental_tags))
    if not intervals or any(name not in INTERVAL_TABLE for name in intervals):
        raise ValueError('Interval set must contain supported names: ' + ', '.join(INTERVAL_TABLE))
    if not tags or any(tag not in TAG_TO_ALTER for tag in tags):
        raise ValueError('Accidental tags must contain natural, sharp and/or flat.')
    if direction not in ('up', 'down', 'both') or position_tag not in ('up', 'down', 'auto'):
        raise ValueError('Invalid interval direction or position tag.')
    if position_tag != 'auto' and direction != 'both' and position_tag != direction:
        raise ValueError('Direction conflicts with position-tag; use position-tag=auto or matching directions.')
    if on_unsatisfiable not in ('adjust-base', 'error'):
        raise ValueError('on-unsatisfiable must be adjust-base or error.')
    directions = [position_tag] if position_tag != 'auto' else (['up', 'down'] if direction == 'both' else [direction])
    allowed_alters = {TAG_TO_ALTER[tag] for tag in tags}
    rng = random.Random(seed)

    def candidates_for(base):
        candidates = []
        for name in intervals:
            for travel in directions:
                target = required_alter_for_interval(*base, name, travel)
                if target[0] is not None and target[2] in allowed_alters:
                    candidates.append((name, travel, target))
        return candidates

    plans = []
    for part in root.findall('part'):
        for measure_index, events in enumerate(collect_events_by_measure(part), 1):
            for base_event, target_event in pair_whole_with_quarter(events):
                original_base = base_event['pitch']
                base = original_base
                candidates = candidates_for(base)
                if not candidates and on_unsatisfiable == 'adjust-base':
                    # Minimal accidental change; preserve the base's staff position and octave.
                    alterations = sorted(TAG_TO_ALTER.values(), key=lambda alter: (abs(alter - original_base[2]), abs(alter), alter))
                    for alteration in alterations:
                        trial_base = original_base[:2] + (alteration,)
                        candidates = candidates_for(trial_base)
                        if candidates:
                            base = trial_base
                            break
                if not candidates:
                    raise ValueError(f'No valid interval in part {part.get("id", "?")}, measure {measure_index}, onset {base_event["onset"]}, base {original_base}. Change constraints or use --on-unsatisfiable adjust-base.')
                name, travel, target = rng.choice(candidates)
                plans.append((base_event['note'], target_event['note'], base, target, name, travel, base != original_base))
    if not plans:
        raise ValueError('Template contains no whole-note/quarter-note interval pairs.')

    # Do not mutate anything until every exercise has a feasible answer.
    for base_note, target_note, base, target, name, travel, _ in plans:
        set_pitch(base_note, *base)
        set_pitch(target_note, *target)
        base_note.attrib.pop('print-object', None)
        target_note.attrib.pop('print-object', None)
        written_base, written_target = get_pitch(base_note), get_pitch(target_note)
        sign = 1 if travel == 'up' else -1
        distance = midi_of(*written_target) - midi_of(*written_base)
        letter_distance = ((written_target[1] - written_base[1]) * 7
                           + STEP_TO_INDEX[written_target[0]] - STEP_TO_INDEX[written_base[0]])
        if (distance != sign * INTERVAL_TABLE[name][1]
                or letter_distance != sign * INTERVAL_TABLE[name][0]
                or written_target[2] not in allowed_alters):
            raise ValueError('Generated interval failed pitch, spelling or accidental validation.')
    if profile_name:
        append_profile_to_credit_words(root, profile_name)
    return {'changed': len(plans), 'adjusted_bases': sum(plan[-1] for plan in plans)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--set', default=','.join(INTERVAL_TABLE))
    parser.add_argument('--direction', default='both', choices=['up', 'down', 'both'])
    parser.add_argument('--position-tag', default='auto', choices=['up', 'down', 'auto'])
    parser.add_argument('--accidental-tags', default='natural,sharp,flat')
    parser.add_argument('--on-unsatisfiable', default='adjust-base', choices=['adjust-base', 'error'],
                        help='Adjust the base accidental minimally, or fail without writing output.')
    parser.add_argument('--resample-attempts', type=int, default=None,
                        help='Deprecated: all feasible candidates are now enumerated.')
    parser.add_argument('--require-tag-match', default='true',
                        help='Deprecated: constraints are always enforced.')
    parser.add_argument('--seed', type=int)
    parser.add_argument('--profile-name', default='')
    args = parser.parse_args()
    try:
        if args.require_tag_match.lower() not in ('true', '1', 'yes', 'y'):
            raise ValueError('require-tag-match=false is no longer supported; use --on-unsatisfiable adjust-base.')
        if args.resample_attempts is not None and args.resample_attempts <= 0:
            raise ValueError('resample-attempts must be positive.')
        tree = parse_score(args.input)
        result = generate_intervals(tree.getroot(), interval_set=parse_csv_list(args.set),
                                    direction=args.direction, position_tag=args.position_tag,
                                    accidental_tags=parse_csv_list(args.accidental_tags),
                                    on_unsatisfiable=args.on_unsatisfiable, seed=args.seed,
                                    profile_name=args.profile_name)
        write_tree(tree, args.output)
    except (ValueError, ET.ParseError, OSError) as exc:
        parser.error(str(exc))
    print(f'Intervals: generated {result["changed"]} validated targets; adjusted {result["adjusted_bases"]} base accidentals. Wrote {args.output}')


if __name__ == '__main__':
    main()
