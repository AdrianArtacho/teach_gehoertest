/* MusicXML generation shared by the browser UI and regression tests. */
"use strict";
const STEP_TO_INDEX = { C: 0, D: 1, E: 2, F: 3, G: 4, A: 5, B: 6 };
const INDEX_TO_STEP = ["C", "D", "E", "F", "G", "A", "B"];
const NAT_SEMITONES = [0, 2, 4, 5, 7, 9, 11];
const INTERVAL_TABLE = {
  m2: [1, 1],
  M2: [1, 2],
  m3: [2, 3],
  M3: [2, 4],
  P4: [3, 5],
  TT: [4, 6],
  P5: [4, 7],
  m6: [5, 8],
  M6: [5, 9],
  m7: [6, 10],
  M7: [6, 11],
  P8: [7, 12],
};
const TRIADS = {
  maj: [0, 4, 7],
  min: [0, 3, 7],
  dim: [0, 3, 6],
  aug: [0, 4, 8],
};
const ACCIDENTALS = { natural: 0, sharp: 1, flat: -1 };
const NOTE_ORDER = [
  "grace",
  "cue",
  "chord",
  "pitch",
  "unpitched",
  "rest",
  "duration",
  "tie",
  "instrument",
  "footnote",
  "level",
  "voice",
  "type",
  "dot",
  "accidental",
  "time-modification",
  "stem",
  "notehead",
  "notehead-text",
  "staff",
  "beam",
  "notations",
  "lyric",
  "play",
  "listen",
];
function children(el, name) {
  return Array.from(el.children).filter((x) => x.tagName === name);
}
function child(el, name) {
  return children(el, name)[0] || null;
}
function value(el, name, fallback = "") {
  return child(el, name)?.textContent.trim() ?? fallback;
}
function element(doc, name, text = null) {
  const el = doc.createElement(name);
  if (text !== null) el.textContent = String(text);
  return el;
}
function orderNote(note) {
  const list = Array.from(note.children);
  list.sort((a, b) => {
    const rank = (t) => (NOTE_ORDER.includes(t) ? NOTE_ORDER.indexOf(t) : 999);
    return rank(a.tagName) - rank(b.tagName);
  });
  list.forEach((x) => note.appendChild(x));
}
function parseScore(text) {
  const doc = new DOMParser().parseFromString(text, "application/xml");
  if (doc.querySelector("parsererror"))
    throw new Error(
      "Invalid XML template. Check that the file is uncompressed MusicXML.",
    );
  if (
    doc.documentElement.tagName !== "score-partwise" ||
    doc.documentElement.namespaceURI
  )
    throw new Error(
      "Expected an uncompressed, unnamespaced score-partwise MusicXML document.",
    );
  if (
    !child(doc.documentElement, "part-list") ||
    !doc.querySelector("part > measure")
  )
    throw new Error(
      "MusicXML must include a part-list and at least one measure.",
    );
  for (const n of doc.querySelectorAll("note")) {
    if (child(n, "pitch")) getPitch(n);
    if (child(n, "pitch") && child(n, "rest"))
      throw new Error("A MusicXML note cannot also be a rest.");
    if (!child(n, "grace")) {
      const d = Number(value(n, "duration", "NaN"));
      if (!Number.isInteger(d) || d <= 0)
        throw new Error(
          "Every non-grace note must have a positive integer duration.",
        );
    }
  }
  return doc;
}
function serializeScore(doc) {
  doc.querySelectorAll("note").forEach(orderNote);
  return new XMLSerializer().serializeToString(doc);
}
function mulberry32(a) {
  return function () {
    let t = (a += 0x6d2b79f5);
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
function rngFor(opts) {
  const seed = opts.seed ?? 42;
  if (!Number.isSafeInteger(seed)) throw new Error("Seed must be an integer.");
  return mulberry32(seed >>> 0);
}
function choice(rng, a) {
  if (!a.length) throw new Error("No eligible choices.");
  return a[Math.floor(rng() * a.length)];
}
function sample(rng, a, k) {
  const copy = a.slice();
  for (let i = copy.length - 1; i > 0; i--) {
    const j = Math.floor(rng() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy.slice(0, k);
}
function allowedTags(tags) {
  const list = tags ?? ["natural", "sharp", "flat"];
  if (!list.length || list.some((t) => !(t in ACCIDENTALS)))
    throw new Error("Accidental tags must be natural, sharp, or flat.");
  return [...new Set(list.map((t) => ACCIDENTALS[t]))];
}
function midiOf(step, octave, alter = 0) {
  return NAT_SEMITONES[STEP_TO_INDEX[step]] + 12 * (octave + 1) + alter;
}
function getPitch(note) {
  const p = child(note, "pitch");
  if (!p) return null;
  const step = value(p, "step"),
    octave = Number(value(p, "octave", "NaN")),
    alter = Number(value(p, "alter", "0"));
  if (
    !(step in STEP_TO_INDEX) ||
    !Number.isInteger(octave) ||
    octave < 0 ||
    octave > 9 ||
    !Number.isInteger(alter) ||
    Math.abs(alter) > 2
  )
    throw new Error(
      "Unsupported pitch: expected a letter, octave 0–9, and at most a double accidental.",
    );
  return { step, octave, alter };
}
function clearAccidental(n) {
  children(n, "accidental").forEach((x) => x.remove());
}
function setPitch(n, p) {
  if (
    !(p.step in STEP_TO_INDEX) ||
    !Number.isInteger(p.octave) ||
    p.octave < 0 ||
    p.octave > 9 ||
    !Number.isInteger(p.alter) ||
    Math.abs(p.alter) > 2
  )
    throw new Error("Generated pitch is outside the supported notation range.");
  children(n, "pitch")
    .concat(children(n, "rest"), children(n, "unpitched"))
    .forEach((x) => x.remove());
  const pitch = element(n.ownerDocument, "pitch");
  pitch.append(element(n.ownerDocument, "step", p.step));
  if (p.alter !== 0) pitch.append(element(n.ownerDocument, "alter", p.alter));
  pitch.append(element(n.ownerDocument, "octave", p.octave));
  n.append(pitch);
  clearAccidental(n);
  orderNote(n);
}
function setAlter(n, a) {
  const p = getPitch(n);
  if (p) setPitch(n, { ...p, alter: a });
}
function isPitched(n) {
  return !!child(n, "pitch");
}
function isVisible(n) {
  return n.getAttribute("print-object") !== "no";
}
function setVisible(n, visible) {
  if (visible) n.removeAttribute("print-object");
  else n.setAttribute("print-object", "no");
}
function staff(n) {
  return value(n, "staff", "1");
}
function voice(n) {
  return value(n, "voice", "1");
}
function diatonic(p) {
  return p.octave * 7 + STEP_TO_INDEX[p.step];
}
function diatonicPitch(index) {
  const octave = Math.floor(index / 7);
  return { step: INDEX_TO_STEP[((index % 7) + 7) % 7], octave };
}
function anchorsInMeasure(m) {
  const notes = children(m, "note").filter(isPitched);
  if (!notes.length) return [];
  const apex = notes.reduce((a, b) =>
    diatonic(getPitch(b)) > diatonic(getPitch(a)) ? b : a,
  );
  return [...new Set([notes[0], apex, notes[notes.length - 1]])];
}
function appendProfileCredit(doc, profile) {
  if (!profile) return;
  let cw = doc.querySelector("credit-words");
  if (!cw) {
    const cr = element(doc, "credit");
    cr.setAttribute("page", "1");
    cw = element(doc, "credit-words", "Hören und Notieren");
    cr.append(cw);
    doc.documentElement.insertBefore(
      cr,
      child(doc.documentElement, "part-list"),
    );
  }
  cw.textContent =
    cw.textContent.replace(/\s*\(Profile:.*?\)$/, "") +
    ` (Profile: ${profile})`;
}
function measureEvents(m) {
  let time = 0,
    previous = 0,
    maxEnd = 0,
    leader = null;
  const out = [];
  for (const el of m.children) {
    const duration = Number(value(el, "duration", "0"));
    if (el.tagName === "backup") {
      time -= duration;
      if (time < 0)
        throw new Error(
          `Measure ${m.getAttribute("number")}: backup precedes the measure start.`,
        );
    } else if (el.tagName === "forward") time += duration;
    else if (el.tagName === "note") {
      const chord = !!child(el, "chord"),
        onset = chord ? previous : time;
      const event = {
        el,
        onset,
        duration,
        voice: chord ? value(el, "voice", leader?.voice ?? "1") : voice(el),
        staff: chord ? value(el, "staff", leader?.staff ?? "1") : staff(el),
        type: value(el, "type"),
        pitch: getPitch(el),
        chord,
      };
      out.push(event);
      if (!chord) leader = event;
      maxEnd = Math.max(maxEnd, onset + duration);
      if (!chord) {
        previous = time;
        if (!child(el, "grace")) time += duration;
      }
    }
  }
  return { events: out, length: Math.max(time, maxEnd) };
}
function hideArticulations(doc) {
  for (const ns of Array.from(doc.querySelectorAll("note > notations"))) {
    const arts = children(ns, "articulations");
    if (!arts.length) continue;
    for (const art of arts) {
      art.removeAttribute("print-object");
      art
        .querySelectorAll("[print-object]")
        .forEach((x) => x.removeAttribute("print-object"));
    }
    if (Array.from(ns.children).every((x) => x.tagName === "articulations"))
      ns.setAttribute("print-object", "no");
    else {
      const hidden = element(doc, "notations");
      hidden.setAttribute("print-object", "no");
      arts.forEach((art) => hidden.append(art));
      ns.after(hidden);
    }
  }
}
function generateScales(text, opts = {}) {
  const doc = parseScore(text),
    rng = rngFor(opts),
    allowed = allowedTags(opts.accTags),
    nonzero = allowed.filter((a) => a !== 0);
  const all = Array.from(doc.querySelectorAll("note")).filter(isPitched),
    anchors = new Set(
      Array.from(doc.querySelectorAll("part > measure")).flatMap(
        anchorsInMeasure,
      ),
    );
  if (!all.length) throw new Error("The scales template has no pitched notes.");
  all.forEach((n) => setVisible(n, true));
  if (opts.forceAnchorsNatural !== false)
    anchors.forEach((n) => setAlter(n, 0));
  const pool = all.filter((n) => !anchors.has(n));
  if (!pool.length)
    throw new Error("No non-anchor scale notes are eligible for alteration.");
  let k;
  if (opts.alterCount != null) {
    if (
      !Number.isInteger(opts.alterCount) ||
      opts.alterCount < 0 ||
      opts.alterCount > pool.length
    )
      throw new Error(
        `Alter count must be an integer from 0 to ${pool.length}.`,
      );
    k = opts.alterCount;
  } else if (opts.alterRatio != null) {
    if (
      !Number.isFinite(opts.alterRatio) ||
      opts.alterRatio < 0 ||
      opts.alterRatio > 1
    )
      throw new Error("Alter ratio must be between 0 and 1.");
    k = Math.round(opts.alterRatio * pool.length);
    if (opts.alterRatio > 0 && !pool.length)
      throw new Error("No non-anchor scale notes are eligible for alteration.");
  } else k = nonzero.length ? pool.length : 0;
  if (k > 0 && !nonzero.length)
    throw new Error(
      "A positive alteration quota requires sharp or flat; use ratio 0 for natural-only scales.",
    );
  const selected = new Set(sample(rng, pool, k));
  pool.forEach((n) => setAlter(n, selected.has(n) ? choice(rng, nonzero) : 0));
  if (opts.hideArticulations) hideArticulations(doc);
  appendProfileCredit(doc, opts.profile);
  if (opts.stats)
    Object.assign(opts.stats, { changed: k, eligible: pool.length });
  return serializeScore(doc);
}
function diatonicAdvance(step, octave, steps, direction) {
  const p = diatonicPitch(
    octave * 7 + STEP_TO_INDEX[step] + (direction === "down" ? -steps : steps),
  );
  return [p.step, p.octave];
}
function requiredAlter(base, name, direction) {
  if (!(name in INTERVAL_TABLE)) throw new Error(`Unknown interval: ${name}`);
  let [steps, semitones] = INTERVAL_TABLE[name];
  if (direction === "down") semitones = -semitones;
  const [step, octave] = diatonicAdvance(
      base.step,
      base.octave,
      steps,
      direction,
    ),
    alter =
      midiOf(base.step, base.octave, base.alter) +
      semitones -
      midiOf(step, octave);
  return Math.abs(alter) <= 2 && octave >= 0 && octave <= 9
    ? { step, octave, alter }
    : null;
}
function generateIntervals(text, opts = {}) {
  const doc = parseScore(text),
    rng = rngFor(opts),
    set = opts.set ?? Object.keys(INTERVAL_TABLE),
    allowed = allowedTags(opts.accTags);
  if (!set.length || set.some((x) => !(x in INTERVAL_TABLE)))
    throw new Error(
      `Interval set must contain only: ${Object.keys(INTERVAL_TABLE).join(", ")}.`,
    );
  const direction = opts.direction ?? "both",
    position = opts.positionTag ?? "auto",
    policy = opts.onUnsatisfiable ?? "adjust-base";
  if (
    !["up", "down", "both"].includes(direction) ||
    !["auto", "up", "down"].includes(position)
  )
    throw new Error("Invalid interval direction or position.");
  if (position !== "auto" && direction !== "both" && position !== direction)
    throw new Error(
      "Direction and position conflict. Choose automatic position or matching directions.",
    );
  if (!["adjust-base", "error"].includes(policy))
    throw new Error("Unknown unsatisfied-constraint policy.");
  const dirs =
    position !== "auto"
      ? [position]
      : direction === "both"
        ? ["up", "down"]
        : [direction];
  let changed = 0,
    adjusted = 0;
  const candidates = (base) =>
    set
      .flatMap((name) =>
        dirs.map((dir) => ({
          name,
          dir,
          pitch: requiredAlter(base, name, dir),
        })),
      )
      .filter((c) => c.pitch && allowed.includes(c.pitch.alter));
  for (const m of doc.querySelectorAll("part > measure")) {
    const evs = measureEvents(m).events,
      used = new Set();
    for (const baseEv of evs.filter((e) => e.pitch && e.type === "whole")) {
      const targets = evs.filter(
        (e) =>
          e.pitch &&
          e.type === "quarter" &&
          e.onset === baseEv.onset &&
          e.voice !== baseEv.voice &&
          !used.has(e.el),
      );
      if (targets.length !== 1)
        throw new Error(
          `Measure ${m.getAttribute("number")}: each interval needs exactly one simultaneous quarter-note target in a different voice.`,
        );
      const target = targets[0];
      used.add(target.el);
      let base = getPitch(baseEv.el),
        options = candidates(base);
      if (!options.length && policy === "adjust-base") {
        const alts = [0, 1, -1]
          .filter((a) => a !== base.alter)
          .sort(
            (a, b) =>
              Math.abs(a - base.alter) - Math.abs(b - base.alter) ||
              Math.abs(a) - Math.abs(b),
          );
        for (const alter of alts) {
          const proposed = { ...base, alter };
          options = candidates(proposed);
          if (options.length) {
            base = proposed;
            setPitch(baseEv.el, base);
            adjusted++;
            break;
          }
        }
      }
      if (!options.length)
        throw new Error(
          `Measure ${m.getAttribute("number")}: no interval satisfies the set, direction and accidental tags for ${base.step}${base.octave}.`,
        );
      const selected = choice(rng, options);
      setPitch(target.el, selected.pitch);
      setVisible(baseEv.el, true);
      setVisible(target.el, true);
      const actual =
        midiOf(
          selected.pitch.step,
          selected.pitch.octave,
          selected.pitch.alter,
        ) - midiOf(base.step, base.octave, base.alter);
      if (
        actual !==
        (selected.dir === "down" ? -1 : 1) * INTERVAL_TABLE[selected.name][1]
      )
        throw new Error("Generated interval failed pitch validation.");
      changed++;
    }
    if (evs.some((e) => e.pitch && e.type === "quarter" && !used.has(e.el)))
      throw new Error(
        `Measure ${m.getAttribute("number")}: unpaired quarter-note interval target.`,
      );
  }
  if (!changed)
    throw new Error(
      "The interval template has no whole-note/quarter-note pairs.",
    );
  appendProfileCredit(doc, opts.profile);
  if (opts.stats) Object.assign(opts.stats, { changed, adjusted });
  return serializeScore(doc);
}
function spelledPitch(index, midi) {
  const p = diatonicPitch(index);
  return { ...p, alter: midi - midiOf(p.step, p.octave) };
}
function chordPitches(bass, kind, inversion, reference, externalBass) {
  const i = { root: 0, first: 1, second: 2 }[inversion],
    intervals = TRIADS[kind],
    rootIndex = diatonic(bass) - i * 2,
    rootMidi = midiOf(bass.step, bass.octave, bass.alter) - intervals[i];
  const pitches = intervals.map((semi, j) =>
    spelledPitch(rootIndex + j * 2, rootMidi + semi),
  );
  let arranged = [...pitches.slice(i), ...pitches.slice(0, i)];
  for (let j = 1; j < arranged.length; j++)
    while (
      midiOf(arranged[j].step, arranged[j].octave, arranged[j].alter) <=
      midiOf(
        arranged[j - 1].step,
        arranged[j - 1].octave,
        arranged[j - 1].alter,
      )
    )
      arranged[j] = { ...arranged[j], octave: arranged[j].octave + 1 };
  if (externalBass) {
    let shift = Math.round(
      (midiOf(reference.step, reference.octave, reference.alter) -
        midiOf(arranged[0].step, arranged[0].octave, arranged[0].alter)) /
        12,
    );
    while (
      midiOf(arranged[0].step, arranged[0].octave + shift, arranged[0].alter) <=
      midiOf(bass.step, bass.octave, bass.alter)
    )
      shift++;
    arranged = arranged.map((p) => ({ ...p, octave: p.octave + shift }));
  }
  return arranged;
}
function cloneChordTone(root, pitch) {
  const n = element(root.ownerDocument, "note");
  n.append(element(root.ownerDocument, "chord"));
  for (const tag of [
    "duration",
    "voice",
    "type",
    "dot",
    "time-modification",
    "stem",
    "staff",
  ])
    for (const el of children(root, tag)) n.append(el.cloneNode(true));
  setPitch(n, pitch);
  return n;
}
function generateChords(text, opts = {}) {
  const doc = parseScore(text),
    rng = rngFor(opts),
    kinds = opts.triads ?? ["maj", "min", "dim"],
    inversion = opts.inversion ?? "random";
  if (!kinds.length || kinds.some((k) => !(k in TRIADS)))
    throw new Error(
      "Triads must be a non-empty selection of maj, min, dim, aug.",
    );
  if (!["root", "first", "second", "random"].includes(inversion))
    throw new Error("Invalid chord inversion.");
  let changed = 0;
  if (doc.querySelector("note > grace"))
    throw new Error("Chord generation does not support grace notes.");
  for (const part of children(doc.documentElement, "part")) {
    const hasBass = Array.from(part.querySelectorAll("note")).some(
      (n) => Number(staff(n)) > 1,
    );
    for (const m of children(part, "measure")) {
      const evs = measureEvents(m).events.filter((e) => e.pitch),
        groups = new Map();
      for (const ev of evs) {
        if (hasBass && ev.staff !== "1") continue;
        const key = `${ev.onset}:${ev.staff}:${ev.voice}`;
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(ev);
      }
      for (const group of groups.values()) {
        const leaders = group.filter((e) => !e.chord);
        if (leaders.length !== 1)
          throw new Error(
            "Each chord event must have exactly one advancing root note.",
          );
        const first = leaders[0];
        if (group.some((e) => e.duration !== first.duration))
          throw new Error("Chord tones must have equal durations.");
        const basses = evs
          .filter(
            (e) =>
              Number(e.staff) > 1 &&
              e.onset <= first.onset &&
              e.onset + e.duration > first.onset,
          )
          .sort(
            (a, b) =>
              midiOf(a.pitch.step, a.pitch.octave, a.pitch.alter) -
              midiOf(b.pitch.step, b.pitch.octave, b.pitch.alter),
          );
        if (hasBass && !basses.length)
          throw new Error(
            `Measure ${m.getAttribute("number")}: upper chord has no simultaneous bass prompt.`,
          );
        const lowest = group.reduce((a, b) =>
          midiOf(b.pitch.step, b.pitch.octave, b.pitch.alter) <
          midiOf(a.pitch.step, a.pitch.octave, a.pitch.alter)
            ? b
            : a,
        ).pitch;
        const bass = basses.length ? basses[0].pitch : lowest,
          kind = choice(rng, kinds),
          inv =
            inversion === "random"
              ? choice(rng, ["root", "first", "second"])
              : inversion;
        const pitches = chordPitches(
          bass,
          kind,
          inv,
          lowest,
          basses.length > 0,
        );
        group.filter((e) => e !== first).forEach((e) => e.el.remove());
        for (const tag of ["tie", "notations", "accidental"])
          children(first.el, tag).forEach((x) => x.remove());
        setPitch(first.el, pitches[0]);
        setVisible(first.el, true);
        let previous = first.el;
        for (const p of pitches.slice(1)) {
          const n = cloneChordTone(first.el, p);
          previous.after(n);
          previous = n;
        }
        if (
          new Set(pitches.map((p) => midiOf(p.step, p.octave, p.alter) % 12))
            .size !== 3
        )
          throw new Error("Generated chord has duplicate pitch classes.");
        changed++;
      }
    }
  }
  if (!changed)
    throw new Error("The chord template has no pitched chord events.");
  appendProfileCredit(doc, opts.profile);
  if (opts.stats) opts.stats.changed = changed;
  return serializeScore(doc);
}
function stripRestGraphics(n) {
  for (const tag of ["stem", "beam", "accidental", "notehead", "notehead-text"])
    children(n, tag).forEach((x) => x.remove());
  for (const notations of children(n, "notations")) {
    children(notations, "articulations").forEach((x) => x.remove());
  }
}
function tieRecords(doc) {
  const records = [];
  for (const part of children(doc.documentElement, "part")) {
    let offset = 0,
      divisions = 1;
    for (const m of children(part, "measure")) {
      const d =
        child(m, "attributes") && value(child(m, "attributes"), "divisions");
      if (d) divisions = Number(d);
      const { events, length } = measureEvents(m);
      for (const ev of events)
        records.push({
          ...ev,
          part,
          onset: offset + ev.onset / divisions,
          end: offset + (ev.onset + ev.duration) / divisions,
          ties: children(ev.el, "tie").map((x) => x.getAttribute("type")),
        });
      offset += length / divisions;
    }
  }
  return records;
}
function repairTies(doc, records) {
  for (const n of doc.querySelectorAll("note")) {
    children(n, "tie").forEach((x) => x.remove());
    for (const ns of children(n, "notations"))
      children(ns, "tied").forEach((x) => x.remove());
  }
  const open = new Map();
  function add(n, type) {
    n.append(element(doc, "tie"));
    n.lastElementChild.setAttribute("type", type);
    let ns = child(n, "notations");
    if (!ns) {
      ns = element(doc, "notations");
      n.append(ns);
    }
    const t = element(doc, "tied");
    t.setAttribute("type", type);
    ns.append(t);
    orderNote(n);
  }
  for (const rec of records) {
    if (!rec.pitch) continue;
    const key = `${Array.from(doc.querySelectorAll("part")).indexOf(rec.part)}:${rec.staff}:${rec.voice}:${rec.pitch.step}:${rec.pitch.octave}:${rec.pitch.alter}`;
    if (rec.ties.includes("stop")) {
      const start = open.get(key);
      if (
        start &&
        Math.abs(start.end - rec.onset) < 1e-8 &&
        isPitched(start.el) &&
        isPitched(rec.el)
      ) {
        add(start.el, "start");
        add(rec.el, "stop");
      }
      open.delete(key);
    }
    if (rec.ties.includes("start")) open.set(key, rec);
  }
}
// Rebuild explicit beams because notation apps do not consistently regroup
// beamless MusicXML after note/rest randomization.
function rebeamRhythms(doc) {
  const levels = {
    eighth: 1,
    "16th": 2,
    "32nd": 3,
    "64th": 4,
    "128th": 5,
    "256th": 6,
    "512th": 7,
    "1024th": 8,
  };
  doc.querySelectorAll("note > beam").forEach((x) => x.remove());
  function beam(note, number, text) {
    const el = element(doc, "beam", text);
    el.setAttribute("number", String(number));
    note.append(el);
  }
  function finish(group) {
    if (group.length < 2) return;
    const max = Math.max(...group.map((e) => levels[e.type]));
    for (let level = 1; level <= max; level++) {
      let run = [];
      function finishRun() {
        if (run.length > 1)
          run.forEach((index, i) =>
            beam(
              group[index].el,
              level,
              i === 0 ? "begin" : i === run.length - 1 ? "end" : "continue",
            ),
          );
        else if (run.length === 1)
          beam(
            group[run[0]].el,
            level,
            run[0] === group.length - 1 ? "backward hook" : "forward hook",
          );
        run = [];
      }
      group.forEach((e, i) => {
        if (levels[e.type] >= level) run.push(i);
        else finishRun();
      });
      finishRun();
    }
  }
  for (const part of children(doc.documentElement, "part")) {
    let divisions = 1,
      beats = 4,
      denominator = 4;
    for (const m of children(part, "measure")) {
      const attributes = child(m, "attributes");
      if (attributes) {
        const d = value(attributes, "divisions");
        if (d) divisions = Number(d);
        const time = child(attributes, "time");
        if (time && child(time, "beats") && child(time, "beat-type")) {
          beats = value(time, "beats")
            .split("+")
            .reduce((sum, n) => sum + Number(n), 0);
          denominator = Number(value(time, "beat-type"));
        }
      }
      const beat =
        ((divisions * 4) / denominator) *
        (denominator === 8 && beats % 3 === 0 ? 3 : 1);
      if (!Number.isFinite(beat) || beat <= 0)
        throw new Error("Unsupported rhythm meter or divisions.");
      const lanes = new Map();
      for (const e of measureEvents(m).events) {
        const key = `${e.voice}:${e.staff}`;
        if (!lanes.has(key)) lanes.set(key, []);
        lanes.get(key).push(e);
      }
      for (const events of lanes.values()) {
        let group = [];
        for (const e of events.sort((a, b) => a.onset - b.onset)) {
          if (!e.pitch || !levels[e.type]) {
            finish(group);
            group = [];
            continue;
          }
          const previous = group.at(-1);
          if (
            previous &&
            (previous.onset + previous.duration !== e.onset ||
              Math.floor((previous.onset + 1e-8) / beat) !==
                Math.floor((e.onset + 1e-8) / beat))
          ) {
            finish(group);
            group = [];
          }
          group.push(e);
        }
        finish(group);
      }
    }
  }
}
function generateRhythms(text, opts = {}) {
  const doc = parseScore(text),
    rng = rngFor(opts),
    prob = opts.noteProb ?? 0.7;
  if (!Number.isFinite(prob) || prob < 0 || prob > 1)
    throw new Error("Note probability must be between 0 and 1.");
  if (doc.querySelector("note > grace"))
    throw new Error("Rhythm randomization does not support grace notes.");
  const records = tieRecords(doc);
  let changed = 0;
  for (const { el: n } of records) {
    if (child(n, "grace")) continue;
    if (child(n, "chord"))
      throw new Error(
        "Rhythm randomization expects one note or rest per voice at each onset, not chords.",
      );
    if (rng() < prob) {
      if (!isPitched(n)) setPitch(n, { step: "G", octave: 4, alter: 0 });
    } else {
      children(n, "pitch")
        .concat(children(n, "unpitched"))
        .forEach((x) => x.remove());
      if (!child(n, "rest")) n.append(element(doc, "rest"));
      stripRestGraphics(n);
    }
    setVisible(n, true);
    orderNote(n);
    changed++;
  }
  if (!changed)
    throw new Error("The rhythm template contains no duration-bearing notes.");
  repairTies(doc, records);
  rebeamRhythms(doc);
  appendProfileCredit(doc, opts.profile);
  if (opts.stats) opts.stats.changed = changed;
  return serializeScore(doc);
}
function hideNote(n) {
  setVisible(n, false);
  children(n, "beam").forEach((x) => x.remove());
  if (isPitched(n) && !child(n, "stem"))
    n.append(element(n.ownerDocument, "stem", "none"));
  children(n, "stem").forEach((x) => {
    x.textContent = "none";
  });
  for (const tag of ["accidental", "notations", "lyric"])
    children(n, tag).forEach((x) => x.setAttribute("print-object", "no"));
  n.querySelectorAll("tuplet").forEach((x) => {
    x.setAttribute("bracket", "no");
    x.setAttribute("show-number", "none");
    x.setAttribute("show-type", "none");
  });
}
function makeArbeitsblatt(text, mode) {
  const doc = parseScore(text);
  if (mode === "scales") {
    for (const m of doc.querySelectorAll("part > measure")) {
      const anchors = new Set(anchorsInMeasure(m));
      for (const n of children(m, "note").filter(isPitched)) {
        if (anchors.has(n)) setVisible(n, true);
        else hideNote(n);
      }
    }
  } else if (mode === "intervals")
    doc.querySelectorAll("note").forEach((n) => {
      if (value(n, "type") === "quarter") hideNote(n);
    });
  else if (mode === "chords") {
    for (const part of children(doc.documentElement, "part")) {
      const events = children(part, "measure").flatMap(
        (m) => measureEvents(m).events,
      );
      const multiple = events.some((e) => Number(e.staff) > 1);
      events.forEach((e) => {
        if (multiple ? e.staff === "1" : e.chord) hideNote(e.el);
        else setVisible(e.el, true);
      });
    }
  } else if (mode === "rhythms") doc.querySelectorAll("note").forEach(hideNote);
  else throw new Error(`Unknown worksheet section: ${mode}`);
  return serializeScore(doc);
}
