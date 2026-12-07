"""Musical invariants for the supplied interval and scale exercises."""
import copy
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

import generate_intervals as intervals
import generate_scales as scales

ROOT = Path(__file__).resolve().parents[1]
SEMITONES = dict(zip('CDEFGAB', [0, 2, 4, 5, 7, 9, 11]))
INTERVALS = {'m2': (1, 1), 'M2': (1, 2), 'm3': (2, 3), 'M3': (2, 4),
             'P4': (3, 5), 'TT': (4, 6), 'P5': (4, 7), 'm6': (5, 8),
             'M6': (5, 9), 'm7': (6, 10), 'M7': (6, 11), 'P8': (7, 12)}


def template(section):
    return ET.parse(ROOT / 'sibelius' / f'Hoeren_{section}.musicxml').getroot()


def pitch(note):
    p = note.find('pitch')
    return p.findtext('step'), int(p.findtext('octave')), int(p.findtext('alter', '0'))


def chromatic(p):
    step, octave, alter = p
    return 12 * (octave + 1) + SEMITONES[step] + alter


def diatonic(p):
    return 7 * p[1] + 'CDEFGAB'.index(p[0])


def pairs(root):
    # The shipped template has one whole-note base and one quarter target per item.
    for measure in root.findall('part/measure'):
        whole = [n for n in measure.findall('note') if n.find('pitch') is not None and n.findtext('type') == 'whole']
        quarter = [n for n in measure.findall('note') if n.find('pitch') is not None and n.findtext('type') == 'quarter']
        assert len(whole) == len(quarter) == 8
        yield from zip(whole, quarter)


class IntervalTests(unittest.TestCase):
    def test_all_spelled_intervals_in_both_directions(self):
        checked = 0
        for step in 'CDEFGAB':
            for alteration in (-1, 0, 1):
                base = (step, 4, alteration)
                for name, (letters, semitones) in INTERVALS.items():
                    for direction, sign in [('up', 1), ('down', -1)]:
                        target = intervals.required_alter_for_interval(*base, name, direction)
                        self.assertIsNotNone(target[0], (base, name, direction))
                        self.assertEqual(chromatic(target) - chromatic(base), sign * semitones)
                        self.assertEqual(diatonic(target) - diatonic(base), sign * letters)
                        checked += 1
        self.assertEqual(checked, 504)

    def test_every_requested_descending_fifth_is_written(self):
        root = template('intervals')
        result = intervals.generate_intervals(root, interval_set=['P5'], direction='down', seed=42)
        self.assertEqual(result, {'changed': 40, 'adjusted_bases': 0})
        for base, target in pairs(root):
            self.assertEqual(chromatic(pitch(target)) - chromatic(pitch(base)), -7)
            self.assertEqual(diatonic(pitch(target)) - diatonic(pitch(base)), -4)

    def test_all_twelve_profile_constraint_combinations(self):
        for tagset in [('natural',), ('sharp',), ('flat',), ('natural', 'sharp', 'flat')]:
            for position in ('up', 'down', 'auto'):
                with self.subTest(tags=tagset, position=position):
                    root = template('intervals')
                    result = intervals.generate_intervals(root, accidental_tags=tagset, position_tag=position, seed=42)
                    self.assertEqual(result['changed'], 40)
                    for base, target in pairs(root):
                        bp, tp = pitch(base), pitch(target)
                        distance = chromatic(tp) - chromatic(bp)
                        letters = diatonic(tp) - diatonic(bp)
                        self.assertIn(tp[2], [{'natural': 0, 'sharp': 1, 'flat': -1}[tag] for tag in tagset])
                        if position != 'auto':
                            self.assertEqual(distance > 0, position == 'up')
                        self.assertIn((abs(letters), abs(distance)), INTERVALS.values())

    def test_error_policy_is_transactional(self):
        root = template('intervals')
        before = ET.tostring(root)
        with self.assertRaisesRegex(ValueError, 'No valid interval'):
            intervals.generate_intervals(root, accidental_tags=['sharp'], position_tag='up', on_unsatisfiable='error', seed=42)
        self.assertEqual(ET.tostring(root), before)

    def test_valid_bases_are_preserved(self):
        root = template('intervals')
        before = [pitch(base) for base, _ in pairs(root)]
        intervals.generate_intervals(root, seed=7)
        self.assertEqual([pitch(base) for base, _ in pairs(root)], before)

    def test_direction_is_honored_and_conflict_is_rejected(self):
        root = template('intervals')
        intervals.generate_intervals(root, direction='down', seed=42)
        self.assertTrue(all(chromatic(pitch(target)) < chromatic(pitch(base)) for base, target in pairs(root)))
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            intervals.generate_intervals(root, direction='down', position_tag='up')

    def test_unknown_options_and_unpaired_templates_fail(self):
        for options in ({'interval_set': ['p5']}, {'interval_set': []}, {'accidental_tags': ['sharps']}, {'accidental_tags': []}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                intervals.generate_intervals(template('intervals'), **options)
        root = template('intervals')
        measure = root.find('part/measure')
        target = next(n for n in measure.findall('note') if n.find('pitch') is not None and n.findtext('type') == 'quarter')
        target.remove(target.find('pitch'))
        target.insert(0, ET.Element('rest'))
        with self.assertRaisesRegex(ValueError, 'Expected one quarter-note target'):
            intervals.generate_intervals(root)

    def test_pitch_children_and_accidentals_are_consistent(self):
        root = template('intervals')
        intervals.generate_intervals(root, accidental_tags=['flat'], position_tag='down', seed=42)
        for base, target in pairs(root):
            for note in (base, target):
                self.assertIn([child.tag for child in note.find('pitch')], [['step', 'octave'], ['step', 'alter', 'octave']])
                self.assertIsNone(note.find('accidental'))
                self.assertNotEqual(note.get('print-object'), 'no')

    def test_seed_reproducibility(self):
        left, right = template('intervals'), template('intervals')
        intervals.generate_intervals(left, seed=42)
        intervals.generate_intervals(right, seed=42)
        self.assertEqual(ET.tostring(left), ET.tostring(right))


class ScaleTests(unittest.TestCase):
    def test_exact_quota_visible_answers_and_protected_anchors(self):
        root = template('scales')
        result = scales.generate_scales(root, alter_ratio=.3, seed=42)
        self.assertEqual(result, {'anchors': 15, 'eligible': 60, 'altered': 18})
        notes = root.findall('.//note[pitch]')
        self.assertEqual(len(notes), 75)
        self.assertTrue(all(note.get('print-object') != 'no' for note in notes))
        for measure in root.findall('part/measure'):
            notes = measure.findall('note')
            for index in (0, 7, 14):
                self.assertEqual(pitch(notes[index])[2], 0)
        self.assertEqual(sum(pitch(note)[2] != 0 for note in root.findall('.//note[pitch]')), 18)

    def test_profile_quotas_change_difficulty(self):
        for ratio, count in [(0, 0), (.3, 18), (.6, 36), (1, 60)]:
            root = template('scales')
            result = scales.generate_scales(root, accidental_tags=['sharp'], alter_ratio=ratio, seed=42)
            self.assertEqual(result['altered'], count)
            self.assertEqual(sum(pitch(note)[2] == 1 for note in root.findall('.//note[pitch]')), count)
            self.assertTrue(all(pitch(note)[2] in (0, 1) for note in root.findall('.//note[pitch]')))

    def test_natural_only_and_incompatible_positive_quota(self):
        root = template('scales')
        scales.generate_scales(root, accidental_tags=['natural'])
        self.assertTrue(all(pitch(note)[2] == 0 for note in root.findall('.//note[pitch]')))
        with self.assertRaisesRegex(ValueError, 'positive alteration quota'):
            scales.generate_scales(template('scales'), accidental_tags=['natural'], alter_ratio=.3)

    def test_empty_pool_and_invalid_options_fail_without_mutation(self):
        invalid = [({'placeholders': ['E4', 'E5']}, 'No eligible'),
                   ({'alter_count': 61}, 'exceeds'), ({'alter_ratio': 1.1}, 'between'),
                   ({'accidental_tags': ['sharps']}, 'Accidental tags'),
                   ({'target_voice': '99'}, 'no pitched notes'),
                   ({'placeholders': ['H4']}, 'Placeholders')]
        for options, message in invalid:
            root = template('scales')
            before = ET.tostring(root)
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, message):
                scales.generate_scales(root, **options)
            self.assertEqual(ET.tostring(root), before)

    def test_selection_does_not_change_other_voices(self):
        root = template('scales')
        first_measure = root.find('part/measure')
        note = copy.deepcopy(first_measure.find('note'))
        note.find('voice').text = '2'
        note.find('pitch/step').text = 'G'
        note.find('pitch').insert(1, ET.Element('alter'))
        note.find('pitch/alter').text = '-1'
        first_measure.append(note)
        scales.generate_scales(root, target_voice='1', alter_ratio=0, seed=42)
        self.assertEqual(pitch(note), ('G', 4, -1))

    def test_count_overrides_ratio_and_rounding_is_half_up(self):
        root = template('scales')
        result = scales.generate_scales(root, alter_count=7, alter_ratio=.9, seed=42)
        self.assertEqual(result['altered'], 7)
        root = template('scales')
        result = scales.generate_scales(root, alter_ratio=2.5/60, seed=42)
        self.assertEqual(result['altered'], 3)

    def test_articulation_hiding_preserves_other_notation(self):
        root = template('scales')
        note = root.find('part/measure/note')
        notations = ET.SubElement(note, 'notations')
        ET.SubElement(notations, 'slur', {'type': 'start', 'number': '1'})
        articulations = ET.SubElement(notations, 'articulations')
        ET.SubElement(articulations, 'accent')
        scales.generate_scales(root, alter_ratio=.3, seed=42)
        self.assertNotEqual(notations.get('print-object'), 'no')
        self.assertIsNotNone(notations.find('slur'))
        hidden = next(container for container in note.findall('notations')
                      if container.find('articulations') is not None)
        self.assertEqual(hidden.get('print-object'), 'no')
        self.assertIsNone(hidden.find('articulations/accent').get('print-object'))

    def test_seed_reproducibility_and_variation(self):
        roots = [template('scales') for _ in range(3)]
        for root, seed in zip(roots, (42, 42, 99)):
            scales.generate_scales(root, alter_ratio=.3, seed=seed)
        self.assertEqual(ET.tostring(roots[0]), ET.tostring(roots[1]))
        self.assertNotEqual([pitch(note) for note in roots[0].findall('.//note[pitch]')],
                            [pitch(note) for note in roots[2].findall('.//note[pitch]')])


if __name__ == '__main__':
    unittest.main()
