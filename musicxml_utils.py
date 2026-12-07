
import xml.etree.ElementTree as ET
from typing import List, Tuple, Optional

SEMITONES = {"C":0,"D":2,"E":4,"F":5,"G":7,"A":9,"B":11}

def pitch_to_midi(step:str, alter:int, octave:int)->int:
    return (octave+1)*12 + SEMITONES[step] + (alter or 0)

def midi_to_pitch(midi:int)->Tuple[str,int,int]:
    octave = midi//12 - 1
    pc = midi % 12
    choices = {0:("C",0),1:("C",1),2:("D",0),3:("D",1),4:("E",0),5:("F",0),6:("F",1),7:("G",0),8:("G",1),9:("A",0),10:("A",1),11:("B",0)}
    step, alter = choices[pc]
    return step, alter, octave

INTERVAL_TO_SEMITONES = {"m2":1,"M2":2,"m3":3,"M3":4,"P4":5,"TT":6,"P5":7,"m6":8,"M6":9,"m7":10,"M7":11,"P8":12}

def find_sections_by_words(root:ET.Element):
    sections = []
    parts = root.findall("part")
    for pi, part in enumerate(parts):
        for mi, meas in enumerate(part.findall("measure")):
            for d in meas.findall("direction"):
                for w in d.findall(".//words"):
                    if w.text and w.text.strip():
                        sections.append((w.text.strip(), pi, mi))
    return sections

def get_measures_for_section(root:ET.Element, keyword:str)->List[ET.Element]:
    parts = root.findall("part")
    sections = find_sections_by_words(root)
    target=None
    for label, pi, mi in sections:
        if keyword.lower() in label.lower():
            target=(pi,mi,label)
            break
    if target is None:
        return []
    pi, start_mi, _ = target
    following_idx=None
    for label2, pi2, mi2 in sections:
        if pi2==pi and mi2>start_mi:
            following_idx=mi2
            break
    measures = parts[pi].findall("measure")
    return measures[start_mi:] if following_idx is None else measures[start_mi:following_idx]

def find_section_bounds_global(root:ET.Element, keyword:str):
    markers=[]
    for part in root.findall("part"):
        for mi, meas in enumerate(part.findall("measure")):
            for d in meas.findall("direction"):
                for w in d.findall(".//words"):
                    if not (w.text and w.text.strip()):
                        continue
                    txt=w.text.strip()
                    if keyword.lower() in txt.lower():
                        markers.append(("start", mi))
                    else:
                        markers.append(("other", mi))
    starts=[mi for tag,mi in markers if tag=="start"]
    if not starts:
        return None
    start=starts[0]
    after=[mi for tag,mi in markers if mi>start]
    end=min(after) if after else None
    return (start, end)

def first_n_notes_in_measure(measure:ET.Element, n:int=2):
    out=[]
    for note in measure.findall("note"):
        if note.find("rest") is not None:
            continue
        out.append(note)
        if len(out)>=n:
            break
    return out

def note_pitch(note: ET.Element):
    p = note.find("pitch")
    if p is None:
        return None
    step = p.findtext("step")
    try:
        alter = float(p.findtext("alter", "0"))
        octave = int(p.findtext("octave", ""))
    except (TypeError, ValueError):
        raise ValueError("Invalid pitch in MusicXML note") from None
    if step not in SEMITONES or not alter.is_integer() or abs(alter) > 2 or not 0 <= octave <= 9:
        raise ValueError("Unsupported pitch: require C–B, octave 0–9, and at most a double accidental")
    return step, int(alter), octave

# MusicXML note children have a prescribed order, even when importers are permissive.
NOTE_CHILD_ORDER = {tag: i for i, tag in enumerate((
    "grace", "cue", "chord", "pitch", "unpitched", "rest", "duration", "tie",
    "instrument", "footnote", "level", "voice", "type", "dot", "accidental",
    "time-modification", "stem", "notehead", "notehead-text", "staff", "beam",
    "notations", "lyric", "play", "listen",
))}


def normalize_note_order(note):
    note[:] = sorted(list(note), key=lambda el: NOTE_CHILD_ORDER.get(el.tag, 100))
    pitch = note.find("pitch")
    if pitch is not None:
        order = {"step": 0, "alter": 1, "octave": 2}
        pitch[:] = sorted(list(pitch), key=lambda el: order.get(el.tag, 100))


def set_note_pitch(note: ET.Element, step: str, alter: int, octave: int):
    """Set a spelled pitch, removing stale rests and accidental glyphs."""
    alter = 0 if alter is None else alter
    if step not in SEMITONES or int(alter) != alter or abs(alter) > 2 or int(octave) != octave or not 0 <= octave <= 9:
        raise ValueError("Invalid spelled pitch: require C–B, octave 0–9, and at most a double accidental")
    for tag in ("pitch", "unpitched", "rest", "accidental"):
        for el in list(note.findall(tag)):
            note.remove(el)
    pitch = ET.SubElement(note, "pitch")
    ET.SubElement(pitch, "step").text = step
    if alter:
        ET.SubElement(pitch, "alter").text = str(int(alter))
    ET.SubElement(pitch, "octave").text = str(int(octave))
    note.attrib.pop("default-y", None)
    normalize_note_order(note)


def set_note_rest(note):
    """Change a note to a rest without changing duration, dots, or tuplets."""
    for tag in ("pitch", "unpitched", "rest", "accidental", "stem", "notehead", "notehead-text"):
        for el in list(note.findall(tag)):
            note.remove(el)
    ET.SubElement(note, "rest")
    note.attrib.pop("default-y", None)
    normalize_note_order(note)


def parse_score(path):
    try:
        tree = ET.parse(path)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid MusicXML: {exc}") from exc
    root = tree.getroot()
    if root.tag != "score-partwise" or not root.findall("part"):
        raise ValueError("Expected an uncompressed, non-namespaced score-partwise MusicXML score")
    if root.find("part-list") is None:
        raise ValueError("MusicXML must include a part-list")
    if any(not part.findall("measure") for part in root.findall("part")):
        raise ValueError("Every score part must contain measures")
    for note in root.findall(".//note"):
        contents = [tag for tag in ("pitch", "unpitched", "rest") if note.find(tag) is not None]
        if len(contents) != 1:
            raise ValueError("Every note must contain exactly one pitch, unpitched, or rest element")
        if note.find("pitch") is not None:
            try:
                step = note.findtext("pitch/step")
                octave = int(note.findtext("pitch/octave", ""))
                alter = float(note.findtext("pitch/alter", "0"))
                if step not in SEMITONES or not 0 <= octave <= 9 or not alter.is_integer() or abs(alter) > 2:
                    raise ValueError()
            except (TypeError, ValueError):
                raise ValueError("Unsupported pitch: require C–B, octave 0–9, and at most a double accidental") from None
        if note.find("grace") is None:
            try:
                if int(note.findtext("duration", "")) <= 0:
                    raise ValueError()
            except ValueError:
                raise ValueError("Every non-grace note must have a positive integer duration") from None
    return tree


def note_events(measure):
    """Read MusicXML cursor movement; chord tones inherit their leader's onset."""
    events = []
    cursor = 0
    previous = None
    for el in measure:
        if el.tag in ("backup", "forward"):
            duration = int(el.findtext("duration", "0"))
            cursor += (-duration if el.tag == "backup" else duration)
            if cursor < 0:
                raise ValueError(f"Measure {measure.get('number', '?')} moves before its start")
            previous = None
        elif el.tag == "note":
            duration = int(el.findtext("duration", "0"))
            is_chord = el.find("chord") is not None
            if is_chord and previous is None:
                raise ValueError("Chord tone has no preceding note")
            event = {
                "note": el,
                "onset": previous["onset"] if is_chord else cursor,
                "duration": duration,
                "voice": el.findtext("voice", previous["voice"] if is_chord else "1"),
                "staff": el.findtext("staff", previous["staff"] if is_chord else "1"),
            }
            events.append(event)
            if not is_chord:
                cursor += duration
                previous = event
    return events


def scale_anchor_notes(measure, kinds=("first", "last", "apex"), notes=None):
    """Choose stable anchors by staff position, independent of accidentals."""
    if notes is None:
        notes = [n for n in measure.findall("note") if n.find("pitch") is not None]
    if not notes:
        return []
    def position(note):
        step, _, octave = note_pitch(note)
        return 7 * octave + "CDEFGAB".index(step)
    choices = {"first": notes[0], "last": notes[-1], "apex": max(notes, key=position)}
    result = []
    for kind in kinds:
        if kind not in choices:
            raise ValueError(f"Unknown anchor kind: {kind}")
        if choices[kind] not in result:
            result.append(choices[kind])
    return result


def repair_ties(root):
    """Retain only contiguous pitched start/stop pairs, across measure boundaries."""
    from fractions import Fraction
    valid_pairs = []
    all_notes = root.findall(".//note")
    for part in root.findall("part"):
        absolute = Fraction(0)
        divisions = 1
        events = []
        for measure in part.findall("measure"):
            divisions = int(measure.findtext("attributes/divisions", str(divisions)))
            end = Fraction(0)
            for event in note_events(measure):
                duration = Fraction(event["duration"], divisions)
                onset = Fraction(event["onset"], divisions)
                events.append((absolute + onset, absolute + onset + duration, event))
                end = max(end, onset + duration)
            absolute += end
        pending = {}
        for onset, end, event in sorted(events, key=lambda x: x[0]):
            note = event["note"]
            pitch = note_pitch(note)
            if pitch is None:
                continue
            key = (event["voice"], event["staff"], pitch)
            types = {tie.get("type") for tie in note.findall("tie") + note.findall("notations/tied")}
            if "stop" in types and key in pending:
                prior_note, prior_end = pending.pop(key)
                if prior_end == onset:
                    valid_pairs.append((prior_note, note))
            if "start" in types:
                pending[key] = (note, end)
    for note in all_notes:
        for tie in list(note.findall("tie")):
            note.remove(tie)
        for notations in note.findall("notations"):
            for tied in list(notations.findall("tied")):
                notations.remove(tied)
            if not len(notations):
                note.remove(notations)
    for start, stop in valid_pairs:
        for note, kind in ((start, "start"), (stop, "stop")):
            ET.SubElement(note, "tie", {"type": kind})
            notations = note.find("notations")
            if notations is None:
                notations = ET.SubElement(note, "notations")
            ET.SubElement(notations, "tied", {"type": kind})
            normalize_note_order(note)
    return len(valid_pairs)

def append_profile_credit(root, profile_name):
    if not profile_name or not profile_name.strip():
        return
    suffix = f" (Profile: {profile_name.strip()})"
    credit_words = root.find("credit/credit-words")
    if credit_words is None:
        credit = ET.Element("credit", {"page": "1"})
        credit_words = ET.SubElement(credit, "credit-words")
        credit_words.text = "Hören und Notieren"
        index = next((i for i, el in enumerate(root) if el.tag == "part-list"), len(root))
        root.insert(index, credit)
    credit_words.text = (credit_words.text or "Hören und Notieren").split(" (Profile:")[0] + suffix
    title = root.find("work/work-title")
    if title is not None:
        title.text = (title.text or "Hören und Notieren").split(" (Profile:")[0] + suffix


def _deepcopy(el:ET.Element)->ET.Element:
    x = ET.Element(el.tag, el.attrib)
    x.text=el.text
    for c in el:
        x.append(_deepcopy(c))
    return x

def clone_note_as_chord_tone(root_note: ET.Element) -> ET.Element:
    new_note = ET.Element("note", dict(root_note.attrib))
    ET.SubElement(new_note, "chord")
    for tag in ("duration", "instrument", "voice", "type", "dot", "time-modification", "stem", "staff"):
        for el in root_note.findall(tag):
            new_note.append(_deepcopy(el))
    normalize_note_order(new_note)
    return new_note

def _collect_attributes_before_index(part:ET.Element, idx:int)->Optional[ET.Element]:
    measures = part.findall("measure")
    for j in range(min(idx, len(measures))-1, -1, -1):
        at = measures[j].find("attributes")
        if at is not None:
            return _deepcopy(at)
    for j in range(0, len(measures)):
        at = measures[j].find("attributes")
        if at is not None:
            return _deepcopy(at)
    return None

def extract_section_as_new_score(root:ET.Element, start:int, end:Optional[int])->ET.ElementTree:
    new_root = ET.Element("score-partwise", root.attrib)
    for ch in list(root):
        if ch.tag != "part":
            new_root.append(_deepcopy(ch))
    for part in root.findall("part"):
        measures = part.findall("measure")
        seg = measures[start:end] if end is not None else measures[start:]
        new_part = ET.SubElement(new_root, "part", part.attrib)
        if not seg:
            continue
        attrs = _collect_attributes_before_index(part, start)
        for i, m in enumerate(seg):
            m_copy = _deepcopy(m)
            if i==0:
                has_attr = m_copy.find("attributes") is not None
                if not has_attr and attrs is not None:
                    m_copy.insert(0, _deepcopy(attrs))
            new_part.append(m_copy)
    return ET.ElementTree(new_root)

def write_tree(tree:ET.ElementTree, path:str):
    for note in tree.getroot().findall(".//note"):
        normalize_note_order(note)
    tree.write(path, encoding="utf-8", xml_declaration=True)
