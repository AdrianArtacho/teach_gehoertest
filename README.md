# Gehörtest: ear-training worksheets

Create a visible solution score and a student Arbeitsblatt for scales, intervals,
chords, and rhythm from MusicXML templates.

[Open the web generator](https://AdrianArtacho.github.io/teach_gehoertest/).
The web app runs locally in the browser; uploaded scores are not sent to a server.
Leave **Create PDFs as well** enabled to download printable PDFs alongside the
editable MusicXML. **Generate ALL** also creates a combined student worksheet and
a combined solution booklet. PDF rendering may take a few seconds.
To use it from a checkout, run `python3 -m http.server 8000` and open
`http://localhost:8000`. The older single-file HTML URL redirects to `index.html`.

## Python quick start

Requires Python 3.10+. Install the dependencies below. MusicXML generation needs
no notation application; local PDF export additionally requires MuseScore Studio 4.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python uebungsblatt_cli.py --config uebungsblatt.yaml
python uebungsblatt_cli.py --config uebungsblatt.yaml --profile EC8
# Also render individual PDFs and combined worksheet/solution booklets:
python uebungsblatt_cli.py --config uebungsblatt.yaml --profile EC8 --pdf
```

Open the resulting MusicXML in MuseScore, Sibelius, Dorico, or another compatible
notation application to play, edit, or export PDF. Each selected section produces
these pairs in `OUT/`:

| Solution score | Student worksheet |
| --- | --- |
| `Hoeren_scales.musicxml` | `Hoeren_scales_arbeitsblatt.musicxml` |
| `Hoeren_intervals.musicxml` | `Hoeren_intervals_arbeitsblatt.musicxml` |
| `Hoeren_chords.musicxml` | `Hoeren_chords_arbeitsblatt.musicxml` |
| `Hoeren_rhythm.musicxml` | `Hoeren_rhythm_arbeitsblatt.musicxml` |

With PDF output enabled, each MusicXML gets a PDF with the same filename stem.
`Hoeren_arbeitsblatt.pdf` combines the student sheets and `Hoeren_loesungen.pdf`
combines the solutions, in scales, intervals, chords, rhythm order. Local bundles
contain the sections selected for that run.

The Python exporter calls MuseScore automatically, using its MusicXML import and
PDF engraving. It detects a standard installation or a command on `PATH`. To
choose another installation, use `--musescore "/path/to/executable"` or set the
`MUSESCORE_PATH` environment variable. On macOS, the application bundle also works:

```bash
python uebungsblatt_cli.py --config uebungsblatt.yaml --pdf --musescore "/Applications/MuseScore 4.app"
```

The browser uses a bundled OpenSheetMusicDisplay renderer and creates vector PDFs
without MuseScore or a server. Its spacing and page breaks can differ from
MuseScore. Use the local exporter when you want MuseScore's engraving. MusicXML
remains available in either workflow. If browser PDF rendering fails, turn off
**Create PDFs as well** to generate MusicXML separately.

The solution contains the visible answers. Student sheets keep scale anchors,
interval starting notes, and chord bass prompts; rhythm student sheets are blank.
The default `hide` mode preserves playback and hidden answer data. Distribute PDF
or printed worksheets when students should not be able to reveal that data.

All sections, including requested PDFs, are generated and validated in a temporary
directory before the CLI replaces its output files. A generation or PDF conversion
failure preserves the previous set; unrelated files are never deleted.
A successful MusicXML-only run removes older PDFs for the
regenerated sections and old combined bundles. Files for omitted sections are
left alone. Disabling `pdf.combine` removes old combined bundles. Filesystem failures
during the final replacement are not a transactional rollback of the whole set.

## Configuration

Paths are relative to the YAML file, including `outdir`. Absolute paths also work.
Unknown profiles, settings, invalid options, or incompatible templates fail with
an error instead of silently falling back. Omit an input to skip that section.

```yaml
outdir: OUT
seed: 42
pdf:
  enabled: false  # --pdf enables it for one run; --no-pdf overrides true
  combine: true
  timeout: 180    # seconds for the complete MuseScore conversion batch
  # musescore: /path/to/executable
inputs:
  scales: sibelius/Hoeren_scales.musicxml
  intervals: sibelius/Hoeren_intervals.musicxml
  chords: sibelius/Hoeren_chords.musicxml
  rhythms: sibelius/Hoeren_rhythm.musicxml
scales:
  accidental_tags: [natural, sharp, flat]
  alter_ratio: 0.3
intervals:
  set: [m2, M2, m3, M3, P4, TT, P5, m6, M6, m7, M7, P8]
  direction: both
  position_tag: auto
  accidental_tags: [natural, sharp, flat]
  on_unsatisfiable: adjust-base
chords:
  triads: [maj, min, dim]
  inversion: random
rhythms:
  note_prob: 0.7
worksheet:
  scales: hide
  intervals: hide
  chords: hide
  rhythms: hide
```

Profiles override these settings. The supplied EC1–EC12 profiles constrain
interval direction and target accidental. EC1, EC2, and EC3 additionally specify
18, 36, and 60 altered notes out of the 60 eligible scale notes. Their names are
printed in all four section titles. In the web app, the profile-name field is a
label; choose the musical settings with the controls.

### Scales

Each measure's first, last, and highest written note are protected anchors.
The apex is selected by letter and octave, so changing accidentals does not move
it. Anchors are natural by default. The solution shows every pitch; the student
sheet shows only anchors.

`alter_ratio` is the fraction of eligible notes assigned a nonzero accidental;
`alter_count` instead requests an exact count and takes precedence. Ratios round
to the nearest count, with halves rounded up. Unselected eligible notes are
natural. `natural` is the baseline, not a random outcome that reduces the quota.
Natural-only requires a zero quota. With no explicit quota, all eligible notes
are altered when sharp/flat is allowed, and natural-only produces zero alterations.

Optional `placeholders: [F4, G4]` restricts the pool by letter and octave. The old
`[E4, E5]` restriction is incompatible with the supplied template because those
notes are all anchors; it now fails clearly. Optional `anchors`, `target_voice`,
`target_staff`, `force_anchors_natural`, and `hide_articulations` are supported by
the Python pipeline. Voice/staff selectors apply to the generated and student
versions consistently. `accidentals` remains a legacy alias for `accidental_tags`.

These are accidental-dictation patterns, not a named major/minor-scale generator.

### Intervals

Each whole-note base is paired with exactly one simultaneous pitched quarter note
in another voice. Malformed or ambiguous pairs are rejected. `TT` uses diminished
fifth spelling; the other names specify both diatonic size and semitone distance.

`position_tag: auto` follows `direction: up | down | both`. Explicit `up` or `down`
restricts `both`; a contradictory explicit direction is rejected. Candidate notes
must satisfy the requested interval, direction, and target accidental.

For a fixed base, some combinations have no valid answer. `on_unsatisfiable` is:

- `adjust-base` (default): preserve the base letter/octave and try the smallest
  accidental change among natural, sharp, and flat. Report the adjustment count.
- `error`: preserve the template base and fail without producing an unchecked set.

Every resulting pair is validated. An impossible request never keeps the old
answer or silently relaxes the requested target constraints.

### Chords

Every complete chord event is replaced with a diatonically spelled triad.
Allowed qualities are `maj`, `min`, `dim`, and `aug`; inversions are `root`, `first`,
`second`, or `random`. Both YAML settings are forwarded to the generator.

For the supplied grand-staff template, the bass prompt remains fixed. The chord
root is inferred from that bass and the selected inversion; the upper triad is
placed in close position near the original register. For a single-staff template,
the existing lowest chord tone serves as the fixed bass. Chord generation replaces
all old upper tones and clears stale accidental glyphs.

### Rhythm

`note_prob` controls the probability that a rhythmic event sounds: `0` gives all
rests and `1` all notes. Template durations, augmentation dots, and tuplets are
preserved. Existing ties remain only when their endpoints are valid sounding
notes; broken ties are removed from both ends. The generator varies note/rest
patterns, not the template's duration vocabulary.

### Worksheet actions

- `hide` retains musical timing and playback while hiding answers and their marks.
- Interval/chord `delete` removes answer notes and preserves the MusicXML cursor
  using forwards where necessary; other voices stay in place.
- Rhythm `delete` converts events to rests, preserving dots and tuplet notation.
- Scale `delete` is equivalent to `hide`, retaining the listening phrase.

## Reproducibility and web behavior

A seed, template, settings, and generator version determine an output. Change the
seed for another set. Python and JavaScript use different random-number generators;
the same seed does not promise identical scores across the two implementations.
Both follow the same musical constraints and generate fresh chords and rhythms.

Web downloads remain available when switching windows. A successful new result
replaces links for that section; a failed Generate ALL does not publish a partial
set, including when PDF rendering fails. Regenerating one section removes the
combined PDF links so they cannot refer to an older set. Keep `index.html`,
`generator.js`, `app.js`, `pdf-renderer.js`, `vendor/`, and `sibelius/` together when
hosting. The bundled PDF libraries are pinned; see `tests/README.md` for rebuilding.
GitHub Pages is published by `.github/workflows/pages.yml` with its source set to
**GitHub Actions**. The workflow deploys the static app and templates without
fetching the separate `fertigeTests` collection.

Random selection does not promise balanced coverage of every interval or equal
difficulty between sets. Select narrower settings and review the visible solutions
for the intended teaching level.

## Verification

```bash
python -m unittest discover -s tests -p 'test_*.py' -v
```

The tests cover all supplied profiles, exhaustive interval arithmetic, chord
qualities/inversions, 100 rhythm seeds, worksheet timing, option forwarding,
reproducibility, invalid inputs, and preservation of previous outputs on failure.
Browser test instructions are in `tests/README.md`.

The December 2026 fixes were also checked against the official MusicXML 4.0 schema
and rendered through MuseScore 4. The Python and web student rhythm outputs now
both retain hidden playback; earlier Python versions removed it.
