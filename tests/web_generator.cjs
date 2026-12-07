/* Run with: npm install; npm run test:web
 * Optional: CHROME_EXECUTABLE, WEB_TEST_OUTPUT_DIR, PLAYWRIGHT_MODULE.
 * Chromium from `npx playwright install chromium` is used unless Chrome is supplied.
 */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
let playwright;
try {
  playwright = require(process.env.PLAYWRIGHT_MODULE || "playwright");
} catch (error) {
  const bundled =
    "/Applications/ChatGPT.app/Contents/Resources/cua_node/lib/node_modules/playwright";
  if (!fs.existsSync(bundled)) throw error;
  playwright = require(bundled);
}
const root = path.resolve(__dirname, "..");
(async () => {
  const chrome =
    process.env.CHROME_EXECUTABLE ||
    (fs.existsSync(
      "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    )
      ? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
      : undefined);
  const browser = await playwright.chromium.launch({
    headless: true,
    ...(chrome ? { executablePath: chrome } : {}),
  });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.route("https://cdn.tailwindcss.com/**", (route) =>
      route.fulfill({ body: "", contentType: "text/javascript" }),
    );
    await page.route("http://generator.test/**", async (route) => {
      const pathname = decodeURIComponent(
        new URL(route.request().url()).pathname,
      );
      const file = path.resolve(
        root,
        "." + (pathname === "/" ? "/index.html" : pathname),
      );
      if (!file.startsWith(root + path.sep) || !fs.existsSync(file))
        return route.fulfill({ status: 404, body: "Not found" });
      return route.fulfill({
        body: fs.readFileSync(file),
        contentType: file.endsWith(".html")
          ? "text/html"
          : file.endsWith(".js")
            ? "text/javascript"
            : "application/xml",
      });
    });
    await page.goto("http://generator.test/index.html");
    await page.waitForFunction(() =>
      Object.values(repoDefaults).every(Boolean),
    );
    const results = await page.evaluate(async () => {
      let checks = 0;
      function check(condition, message) {
        checks++;
        if (!condition) throw new Error(message);
      }
      function expectFailure(fn, pattern) {
        let error;
        try {
          fn();
        } catch (e) {
          error = e;
        }
        check(
          error && pattern.test(error.message),
          `Expected rejection: ${pattern}; got ${error?.message}`,
        );
      }
      const parse = (text) =>
        new DOMParser().parseFromString(text, "application/xml");
      const notes = (doc) => Array.from(doc.querySelectorAll("note"));
      const pitchOf = (n) => {
        const p = n.querySelector("pitch");
        return p
          ? {
              step: p.querySelector("step").textContent,
              oct: Number(p.querySelector("octave").textContent),
              alt: Number(p.querySelector("alter")?.textContent || 0),
            }
          : null;
      };
      const midi = (p) =>
        ({ C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 })[p.step] +
        12 * (p.oct + 1) +
        p.alt;
      const pitchSignature = (doc) =>
        notes(doc)
          .map((n) => JSON.stringify(pitchOf(n)))
          .join("|");
      const durations = (doc) =>
        Array.from(doc.querySelectorAll("part > measure")).map((m) =>
          Array.from(m.children).reduce(
            (t, n) =>
              t +
              (n.tagName === "note" && !n.querySelector("chord")
                ? Number(n.querySelector("duration")?.textContent || 0)
                : n.tagName === "backup"
                  ? -Number(n.querySelector("duration").textContent)
                  : n.tagName === "forward"
                    ? Number(n.querySelector("duration").textContent)
                    : 0),
            0,
          ),
        );
      const intervalPairs = (doc) =>
        Array.from(doc.querySelectorAll("measure")).flatMap((m) => {
          const ns = Array.from(m.querySelectorAll("note")).filter((n) =>
            pitchOf(n),
          );
          const bases = ns.filter(
              (n) => n.querySelector("type")?.textContent === "whole",
            ),
            targets = ns.filter(
              (n) => n.querySelector("type")?.textContent === "quarter",
            );
          check(
            bases.length === targets.length,
            "Interval prompt/answer count changed",
          );
          return bases.map((n, i) => ({
            base: pitchOf(n),
            target: pitchOf(targets[i]),
          }));
        });
      const originals = { ...repoDefaults },
        outputs = {};
      const scOpts = {
        seed: 42,
        accTags: ["natural", "sharp", "flat"],
        alterRatio: 0.3,
        forceAnchorsNatural: true,
      };
      outputs.scales = generateScales(originals.scales, scOpts);
      outputs.scales_ab = makeArbeitsblatt(outputs.scales, "scales");
      const sc = parse(outputs.scales),
        scab = parse(outputs.scales_ab);
      check(
        notes(sc).filter((n) => pitchOf(n)).length === 75,
        "Scale notes lost",
      );
      check(
        notes(sc).filter((n) => n.getAttribute("print-object") === "no")
          .length === 0,
        "Scale solution hides notes",
      );
      check(
        notes(scab).filter((n) => n.getAttribute("print-object") !== "no")
          .length === 15,
        "Scale worksheet anchor count wrong",
      );
      check(
        notes(sc).filter((n) => pitchOf(n)?.alt !== 0).length === 18,
        "Scale quota must be exactly 18 nonzero accidentals",
      );
      check(
        pitchSignature(sc) === pitchSignature(scab),
        "Scale worksheet changes pitches",
      );
      check(
        outputs.scales === generateScales(originals.scales, scOpts),
        "Scale seed not reproducible",
      );
      check(
        outputs.scales !==
          generateScales(originals.scales, { ...scOpts, seed: 99 }),
        "Scale seed has no effect",
      );
      check(
        notes(
          parse(generateScales(originals.scales, { accTags: ["natural"] })),
        ).every((n) => pitchOf(n)?.alt === 0),
        "Natural-only scales retain accidentals",
      );
      expectFailure(
        () =>
          generateScales(originals.scales, {
            accTags: ["natural"],
            alterRatio: 1,
          }),
        /requires sharp or flat/,
      );
      expectFailure(
        () => generateScales(originals.scales, { alterRatio: 2 }),
        /between 0 and 1/,
      );
      const steps = "CDEFGAB",
        semi = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 };
      for (const step of steps)
        for (const alter of [-1, 0, 1])
          for (const [name, [distance, semitones]] of Object.entries(
            INTERVAL_TABLE,
          ))
            for (const direction of ["up", "down"]) {
              const p = requiredAlter(
                  { step, octave: 4, alter },
                  name,
                  direction,
                ),
                sign = direction === "up" ? 1 : -1;
              check(
                p !== null,
                `Valid ${step}${alter} ${direction} ${name} rejected`,
              );
              check(
                midi({ step: p.step, oct: p.octave, alt: p.alter }) -
                  (semi[step] + 60 + alter) ===
                  sign * semitones,
                "Interval chromatic distance wrong",
              );
              check(
                p.octave * 7 +
                  steps.indexOf(p.step) -
                  (4 * 7 + steps.indexOf(step)) ===
                  sign * distance,
                "Interval diatonic spelling wrong",
              );
            }
      outputs.intervals = generateIntervals(originals.intervals, {
        seed: 42,
        direction: "down",
        set: ["P5"],
      });
      outputs.intervals_ab = makeArbeitsblatt(outputs.intervals, "intervals");
      check(
        intervalPairs(parse(outputs.intervals)).every(
          (p) => midi(p.target) - midi(p.base) === -7,
        ),
        "Descending P5 regression",
      );
      check(
        notes(parse(outputs.intervals_ab)).filter(
          (n) => pitchOf(n) && n.getAttribute("print-object") !== "no",
        ).length === 40,
        "Interval prompts hidden",
      );
      for (const tag of ["natural", "sharp", "flat"])
        for (const positionTag of ["up", "down", "auto"]) {
          const stats = {};
          const result = generateIntervals(originals.intervals, {
            seed: 42,
            accTags: [tag],
            positionTag,
            direction: "both",
            stats,
          });
          const pairs = intervalPairs(parse(result));
          check(pairs.length === 40, "Not all intervals generated");
          check(
            pairs.every(
              (p) => p.target.alt === { natural: 0, sharp: 1, flat: -1 }[tag],
            ),
            "Profile accidental violated",
          );
          check(
            pairs.every(
              (p) =>
                Math.abs(midi(p.target) - midi(p.base)) >= 1 &&
                Math.abs(midi(p.target) - midi(p.base)) <= 12,
            ),
            "Profile interval size violated",
          );
          if (positionTag !== "auto")
            check(
              pairs.every(
                (p) =>
                  (midi(p.target) - midi(p.base)) *
                    (positionTag === "down" ? -1 : 1) >
                  0,
              ),
              "Profile direction violated",
            );
          if (tag === "sharp" && positionTag === "up")
            check(
              stats.adjusted > 0,
              "Impossible original bases were not reported",
            );
        }
      expectFailure(
        () =>
          generateIntervals(originals.intervals, {
            direction: "down",
            positionTag: "up",
          }),
        /conflict/,
      );
      expectFailure(
        () => generateIntervals(originals.intervals, { set: ["p5"] }),
        /Interval set/,
      );
      expectFailure(
        () =>
          generateIntervals(originals.intervals, {
            accTags: ["sharp"],
            direction: "up",
            onUnsatisfiable: "error",
          }),
        /no interval satisfies/,
      );
      expectFailure(() => generateScales("<wrong>", {}), /Invalid XML/);
      expectFailure(() => generateIntervals("<html/>", {}), /score-partwise/);
      expectFailure(
        () => generateChords(originals.chords, { triads: ["wrong"] }),
        /Triads/,
      );
      const chordEvents = (doc) =>
        Array.from(doc.querySelectorAll("measure")).flatMap((m) => {
          const ns = Array.from(m.querySelectorAll("note")).filter((n) =>
            pitchOf(n),
          );
          const upper = [],
            bass = ns
              .filter(
                (n) => (n.querySelector("staff")?.textContent || "1") !== "1",
              )
              .map(pitchOf);
          for (const n of ns.filter(
            (n) => (n.querySelector("staff")?.textContent || "1") === "1",
          )) {
            if (!n.querySelector("chord")) upper.push([]);
            upper.at(-1).push(pitchOf(n));
          }
          return upper.map((chord, i) => ({ chord, bass: bass[i] }));
        });
      const originalBass = chordEvents(parse(originals.chords))
        .map((e) => JSON.stringify(e.bass))
        .join("|");
      for (const [kind, intervals] of Object.entries({
        maj: [0, 4, 7],
        min: [0, 3, 7],
        dim: [0, 3, 6],
        aug: [0, 4, 8],
      }))
        for (const [inversion, index] of Object.entries({
          root: 0,
          first: 1,
          second: 2,
        })) {
          const result = generateChords(originals.chords, {
            seed: 42,
            triads: [kind],
            inversion,
          });
          const events = chordEvents(parse(result));
          check(events.length === 30, "Chord generation omitted events");
          check(
            events.map((e) => JSON.stringify(e.bass)).join("|") ===
              originalBass,
            "Chord bass prompts changed",
          );
          for (const e of events) {
            check(e.chord.length === 3, "Existing chord tones not replaced");
            const root = midi(e.bass) - intervals[index];
            check(
              e.chord
                .map(midi)
                .every((p) =>
                  intervals.includes((((p - root) % 12) + 12) % 12),
                ),
              "Chord quality wrong",
            );
            check(
              (((midi(e.chord[0]) - midi(e.bass)) % 12) + 12) % 12 === 0,
              "Chord inversion wrong",
            );
          }
        }
      outputs.chords = generateChords(originals.chords, { seed: 42 });
      outputs.chords_ab = makeArbeitsblatt(outputs.chords, "chords");
      check(
        pitchSignature(parse(outputs.chords)) ===
          pitchSignature(parse(outputs.chords_ab)),
        "Chord worksheet changes pitches",
      );
      check(
        notes(parse(outputs.chords_ab)).filter(
          (n) => n.getAttribute("print-object") !== "no",
        ).length === 30,
        "Bass prompts not preserved",
      );
      check(
        outputs.chords !== generateChords(originals.chords, { seed: 99 }),
        "Chord seed has no effect",
      );
      const single =
        '<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list><part id="P1"><measure number="1"><attributes><divisions>1</divisions></attributes><note><pitch><step>F</step><octave>4</octave></pitch><duration>4</duration><type>whole</type></note></measure></part></score-partwise>';
      const diminished = parse(
        generateChords(single, { triads: ["dim"], inversion: "root" }),
      );
      check(
        JSON.stringify(notes(diminished).map(pitchOf)) ===
          JSON.stringify([
            { step: "F", oct: 4, alt: 0 },
            { step: "A", oct: 4, alt: -1 },
            { step: "C", oct: 5, alt: -1 },
          ]),
        "Diminished triad enharmonic spelling wrong",
      );
      check(
        notes(
          parse(makeArbeitsblatt(serializeScore(diminished), "chords")),
        ).filter((n) => n.getAttribute("print-object") !== "no").length === 1,
        "Single-staff bass prompt hidden",
      );
      expectFailure(() => generateScales(single, {}), /No non-anchor/);
      const sameVoice = parse(originals.intervals);
      sameVoice.querySelectorAll("voice").forEach((v) => (v.textContent = "1"));
      expectFailure(
        () =>
          generateIntervals(new XMLSerializer().serializeToString(sameVoice)),
        /different voice/,
      );
      const duplicate = parse(originals.intervals),
        quarter = Array.from(duplicate.querySelectorAll("note")).find(
          (n) =>
            pitchOf(n) && n.querySelector("type")?.textContent === "quarter",
        ),
        duplicateNote = quarter.cloneNode(true);
      duplicateNote.insertBefore(
        duplicate.createElement("chord"),
        duplicateNote.firstChild,
      );
      quarter.after(duplicateNote);
      expectFailure(
        () =>
          generateIntervals(new XMLSerializer().serializeToString(duplicate)),
        /exactly one/,
      );
      const unpaired = parse(originals.intervals),
        extra = Array.from(unpaired.querySelectorAll("note"))
          .find(
            (n) =>
              pitchOf(n) && n.querySelector("type")?.textContent === "quarter",
          )
          .cloneNode(true);
      Array.from(unpaired.querySelectorAll("measure")).at(-1).append(extra);
      expectFailure(
        () =>
          generateIntervals(new XMLSerializer().serializeToString(unpaired)),
        /unpaired/,
      );
      const inherited = parse(originals.chords);
      inherited.querySelectorAll("note").forEach((n) => {
        if (n.querySelector("staff")?.textContent === "1") {
          if (n.querySelector("chord")) n.querySelector("voice")?.remove();
          else n.querySelector("voice").textContent = "2";
        }
      });
      check(
        chordEvents(
          parse(
            generateChords(new XMLSerializer().serializeToString(inherited)),
          ),
        ).every((e) => e.chord.length === 3),
        "Chord members failed voice inheritance",
      );
      const sustained =
        '<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list><part id="P1"><measure number="1"><attributes><divisions>1</divisions><staves>2</staves></attributes><note><pitch><step>C</step><octave>4</octave></pitch><duration>2</duration><voice>1</voice><type>half</type><staff>1</staff></note><note><pitch><step>D</step><octave>4</octave></pitch><duration>2</duration><voice>1</voice><type>half</type><staff>1</staff></note><backup><duration>4</duration></backup><note><pitch><step>C</step><octave>3</octave></pitch><duration>4</duration><voice>2</voice><type>whole</type><staff>2</staff></note></measure></part></score-partwise>';
      check(
        notes(
          parse(
            generateChords(sustained, { triads: ["maj"], inversion: "root" }),
          ),
        ).length === 7,
        "Sustained bass does not support later chord",
      );
      const grace = parse(single),
        gn = grace.querySelector("note");
      gn.querySelector("duration").remove();
      gn.insertBefore(grace.createElement("grace"), gn.firstChild);
      expectFailure(
        () => generateRhythms(new XMLSerializer().serializeToString(grace)),
        /grace notes/,
      );
      expectFailure(
        () => generateChords(new XMLSerializer().serializeToString(grace)),
        /grace notes/,
      );
      const rhythmLengths = JSON.stringify(durations(parse(originals.rhythm)));
      for (let seed = 0; seed < 100; seed++) {
        const doc = parse(generateRhythms(originals.rhythm, { seed }));
        check(
          JSON.stringify(durations(doc)) === rhythmLengths,
          "Rhythm duration changed",
        );
        check(notes(doc).length === 95, "Rhythm notes lost");
        check(
          notes(doc).every(
            (n) => !n.querySelector("rest") || !n.querySelector("tie, tied"),
          ),
          "Rest carries a tie",
        );
        const open = new Map();
        let total = 0;
        for (const n of notes(doc)) {
          const dur = Number(n.querySelector("duration").textContent),
            pitch = pitchOf(n),
            key = JSON.stringify(pitch),
            ties = Array.from(n.querySelectorAll(":scope > tie")).map((t) =>
              t.getAttribute("type"),
            );
          if (ties.includes("stop")) {
            check(
              open.has(key) && open.get(key) === total,
              "Orphan/nonadjacent tie stop",
            );
            open.delete(key);
          }
          if (ties.includes("start")) open.set(key, total + dur);
          total += dur;
        }
        check(open.size === 0, "Orphan tie start");
      }
      check(
        notes(parse(generateRhythms(originals.rhythm, { noteProb: 0 }))).every(
          (n) => !!n.querySelector("rest"),
        ),
        "noteProb=0 ignored",
      );
      check(
        notes(parse(generateRhythms(originals.rhythm, { noteProb: 1 }))).every(
          (n) => !!n.querySelector("pitch"),
        ),
        "noteProb=1 ignored",
      );
      expectFailure(
        () => generateRhythms(originals.rhythm, { noteProb: 2 }),
        /between 0 and 1/,
      );
      function rhythmFixture(beats, denominator, types, divisions = 2) {
        return `<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Rhythm</part-name></score-part></part-list><part id="P1"><measure number="1"><attributes><divisions>${divisions}</divisions><time><beats>${beats}</beats><beat-type>${denominator}</beat-type></time></attributes>${types.map((type) => `<note><pitch><step>G</step><octave>4</octave></pitch><duration>${type === "16th" ? divisions / 4 : divisions / 2}</duration><type>${type}</type></note>`).join("")}</measure></part></score-partwise>`;
      }
      for (const [beats, denominator, count, groups] of [
        [4, 4, 8, 4],
        [6, 8, 6, 2],
        [2, 2, 8, 2],
      ]) {
        const doc = parse(
          generateRhythms(
            rhythmFixture(beats, denominator, Array(count).fill("eighth")),
            { noteProb: 1 },
          ),
        );
        const beams = Array.from(doc.querySelectorAll("beam"));
        check(
          beams.filter((b) => b.textContent === "begin").length === groups &&
            beams.filter((b) => b.textContent === "end").length === groups,
          "Meter-aware primary beam groups wrong",
        );
      }
      const hooks = parse(
        generateRhythms(rhythmFixture(1, 4, ["16th", "eighth", "16th"], 4), {
          noteProb: 1,
        }),
      );
      check(
        Array.from(hooks.querySelectorAll('beam[number="2"]'))
          .map((b) => b.textContent)
          .join(",") === "forward hook,backward hook",
        "Isolated secondary beam hooks wrong",
      );
      outputs.rhythm = generateRhythms(originals.rhythm, { seed: 42 });
      outputs.rhythm_ab = makeArbeitsblatt(outputs.rhythm, "rhythms");
      check(
        parse(outputs.rhythm).querySelectorAll("beam").length > 0,
        "Rhythm solution lost all beaming",
      );
      check(
        notes(parse(outputs.rhythm_ab))
          .filter((n) => pitchOf(n))
          .every((n) => n.querySelector("stem")?.textContent === "none"),
        "Hidden rhythm notes without stems leak flags",
      );
      check(
        pitchSignature(parse(outputs.rhythm)) ===
          pitchSignature(parse(outputs.rhythm_ab)),
        "Hidden rhythm playback pitches changed",
      );
      check(
        notes(parse(outputs.rhythm_ab)).every(
          (n) => n.getAttribute("print-object") === "no",
        ),
        "Rhythm worksheet leaks notes",
      );
      check(
        outputs.rhythm !== generateRhythms(originals.rhythm, { seed: 99 }),
        "Rhythm seed has no effect",
      );
      for (const [name, text] of Object.entries(outputs))
        for (const n of notes(parse(text))) {
          const tags = Array.from(n.children).map((x) => x.tagName);
          check(
            tags.every(
              (t, i) =>
                !i || NOTE_ORDER.indexOf(t) >= NOTE_ORDER.indexOf(tags[i - 1]),
            ),
            `${name}: note child order wrong`,
          );
          const p = n.querySelector("pitch");
          if (p)
            check(
              ["step,octave", "step,alter,octave"].includes(
                Array.from(p.children)
                  .map((x) => x.tagName)
                  .join(","),
              ),
              `${name}: pitch child order wrong`,
            );
        }
      // Musical/XML regression checks stay independent of the optional engraving engine.
      $("#include-pdf").checked = false;
      await generateAllFlow();
      check(
        document.querySelectorAll("#downloads a").length === 8,
        "Generate ALL did not publish eight files",
      );
      const href = document.querySelector("#downloads a").href,
        before = await (await fetch(href)).text();
      window.dispatchEvent(new Event("focus"));
      check(
        (await (await fetch(href)).text()) === before,
        "Download expired on focus",
      );
      repoDefaults.chords = "<wrong>";
      let failure = false;
      try {
        await generateAllFlow();
      } catch (e) {
        failure = true;
      }
      repoDefaults.chords = originals.chords;
      check(failure, "Invalid late section did not abort Generate ALL");
      check(
        document.querySelector("#downloads a").href === href,
        "Failed Generate ALL destroyed old downloads",
      );
      check(
        (await (await fetch(href)).text()) === before,
        "Failed Generate ALL revoked old downloads",
      );
      $("#sc-acc-tags").value = "natural";
      $("#sc-acc-tags").dispatchEvent(new Event("change"));
      check(
        $("#sc-alter-ratio").disabled && $("#sc-alter-ratio").value === "0",
        "Natural-only UI leaves incompatible quota",
      );
      await generateScalesFlow();
      const old = downloads.get("Hoeren_scales.musicxml").url;
      await generateScalesFlow();
      let revoked = false;
      try {
        await fetch(old);
      } catch (_) {
        revoked = true;
      }
      check(revoked, "Replaced downloads leak blob URLs");
      return { checks, outputs };
    });
    assert.deepEqual(errors, [], "Browser emitted uncaught errors");
    if (process.env.WEB_TEST_OUTPUT_DIR) {
      fs.mkdirSync(process.env.WEB_TEST_OUTPUT_DIR, { recursive: true });
      for (const [name, text] of Object.entries(results.outputs))
        fs.writeFileSync(
          path.join(process.env.WEB_TEST_OUTPUT_DIR, name + ".musicxml"),
          text,
        );
    }
    await page.goto(
      "http://generator.test/music_xml_ubungsblatt_generator_git_hub_pages_single_file_app.html",
    );
    await page.waitForURL("http://generator.test/index.html");
    console.log(
      `PASS: ${results.checks} browser assertions; all four generators, eight outputs, 504 interval combinations, 100 rhythm seeds, downloads, validation and legacy redirect.`,
    );
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
