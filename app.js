/* Browser controls and downloads; musical generation lives in generator.js. */
"use strict";
const repoDefaults = {
  scales: null,
  intervals: null,
  chords: null,
  rhythm: null,
};
const downloads = new Map();
const $ = (selector) => document.querySelector(selector);
const status = (message) => {
  $("#status").textContent = message;
};
async function tryFetch(path) {
  try {
    const response = await fetch(new URL(path, location.href), {
      cache: "no-store",
    });
    if (!response.ok) return null;
    const text = await response.text();
    parseScore(text);
    return text;
  } catch (_) {
    return null;
  }
}
async function loadRepoDefaults() {
  await Promise.all(
    Object.keys(repoDefaults).map(async (key) => {
      repoDefaults[key] = await tryFetch(`sibelius/Hoeren_${key}.musicxml`);
      const badge = $(`#badge-${key}`);
      badge.textContent = repoDefaults[key]
        ? "default loaded"
        : "upload a template";
      badge.className = repoDefaults[key]
        ? "text-xs px-2 py-0.5 rounded bg-emerald-100 text-emerald-700"
        : "text-xs px-2 py-0.5 rounded bg-slate-200 text-slate-600";
    }),
  );
}
const defaultsReady = loadRepoDefaults();
async function getTemplateText(inputId, key) {
  const file = document.getElementById(inputId).files[0];
  if (file) return file.text();
  await defaultsReady;
  if ($("#use-repo-defaults").checked && repoDefaults[key])
    return repoDefaults[key];
  throw new Error(
    `Missing ${key} template. Upload an uncompressed MusicXML file.`,
  );
}
function prepareDownload(filename, text) {
  const url = URL.createObjectURL(
    new Blob([text], { type: "application/vnd.recordare.musicxml+xml" }),
  );
  const wrap = document.createElement("div");
  wrap.className =
    "flex items-center justify-between bg-slate-100 rounded-lg px-3 py-2";
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.textContent = filename;
  a.rel = "noopener";
  wrap.append(a);
  return { url, wrap };
}
function publishDownloads(files, replaceAll = false) {
  const prepared = new Map();
  try {
    for (const [filename, text] of files)
      prepared.set(filename, prepareDownload(filename, text));
  } catch (error) {
    for (const item of prepared.values()) URL.revokeObjectURL(item.url);
    throw error;
  }
  for (const [name, item] of downloads)
    if (replaceAll || prepared.has(name)) {
      URL.revokeObjectURL(item.url);
      item.wrap.remove();
      downloads.delete(name);
    }
  for (const [name, item] of prepared) {
    downloads.set(name, item);
    $("#downloads").append(item.wrap);
  }
}
function downloadText(filename, text) {
  publishDownloads([[filename, text]]);
}
window.addEventListener("pagehide", (event) => {
  if (!event.persisted)
    for (const item of downloads.values()) URL.revokeObjectURL(item.url);
});
function gatherGlobal() {
  const seed = $("#seed").value === "" ? 42 : Number($("#seed").value);
  if (!Number.isSafeInteger(seed)) throw new Error("Seed must be an integer.");
  return { seed, profile: $("#profile").value.trim() };
}
function readNumber(id, label) {
  const text = document.getElementById(id).value.trim();
  if (!text) throw new Error(`${label} is required.`);
  return Number(text);
}
function gatherScales() {
  return {
    accTags: $("#sc-acc-tags").value.split(","),
    alterRatio: readNumber("sc-alter-ratio", "Altered-note ratio"),
    hideArticulations: $("#sc-hide-art").checked,
    forceAnchorsNatural: $("#sc-force-anchors").checked,
  };
}
function gatherIntervals() {
  return {
    set: $("#iv-set")
      .value.split(",")
      .map((s) => s.trim())
      .filter(Boolean),
    direction: $("#iv-dir").value,
    positionTag: $("#iv-pos").value,
    accTags: $("#iv-acc-tags").value.split(","),
    onUnsatisfiable: $("#iv-unsatisfiable").value,
  };
}
function gatherChords() {
  return {
    triads: $("#ch-triads")
      .value.split(",")
      .map((s) => s.trim())
      .filter(Boolean),
    inversion: $("#ch-inversion").value,
  };
}
function gatherRhythms() {
  return { noteProb: readNumber("rh-note-prob", "Note probability") };
}
function updateScaleControls() {
  const natural = $("#sc-acc-tags").value === "natural",
    input = $("#sc-alter-ratio");
  if (natural) {
    input.dataset.previous = input.value;
    input.value = "0";
    input.disabled = true;
  } else if (input.disabled) {
    input.value = input.dataset.previous || "0.30";
    input.disabled = false;
  }
}
$("#sc-acc-tags").addEventListener("change", updateScaleControls);
const sections = {
  scales: { generate: generateScales, gather: gatherScales, mode: "scales" },
  intervals: {
    generate: generateIntervals,
    gather: gatherIntervals,
    mode: "intervals",
  },
  chords: { generate: generateChords, gather: gatherChords, mode: "chords" },
  rhythm: { generate: generateRhythms, gather: gatherRhythms, mode: "rhythms" },
};
async function prepareSection(key) {
  const section = sections[key],
    opts = { ...gatherGlobal(), ...section.gather(), stats: {} };
  const text = await getTemplateText(`tpl-${key}`, key);
  const result = section.generate(text, opts);
  const worksheet = makeArbeitsblatt(result, section.mode);
  return {
    files: [
      [`Hoeren_${key}.musicxml`, result],
      [`Hoeren_${key}_arbeitsblatt.musicxml`, worksheet],
    ],
    stats: opts.stats,
    key,
  };
}
async function generateSectionFlow(key) {
  const result = await prepareSection(key);
  publishDownloads(result.files);
  status(
    `${key}: ${result.stats.changed} exercises/notes generated.${result.stats.adjusted ? ` Adjusted ${result.stats.adjusted} base accidentals to satisfy the settings.` : ""} Files ready below.`,
  );
  return result;
}
function generateScalesFlow() {
  return generateSectionFlow("scales");
}
function generateIntervalsFlow() {
  return generateSectionFlow("intervals");
}
function generateChordsFlow() {
  return generateSectionFlow("chords");
}
function generateRhythmFlow() {
  return generateSectionFlow("rhythm");
}
async function generateAllFlow() {
  const ready = [];
  for (const key of Object.keys(sections))
    ready.push(await prepareSection(key));
  publishDownloads(
    ready.flatMap((r) => r.files),
    true,
  );
  const adjusted = ready.find((r) => r.key === "intervals").stats.adjusted;
  status(
    `All eight files are ready below.${adjusted ? ` Adjusted ${adjusted} interval base accidentals to satisfy the settings.` : ""}`,
  );
  return ready;
}
let busy = false;
async function runGeneration(fn) {
  if (busy) return;
  busy = true;
  const buttons = Array.from(
    document.querySelectorAll('button[id^="btn-gen-"]'),
  );
  buttons.forEach((b) => (b.disabled = true));
  status("Generating and validating…");
  try {
    await fn();
  } catch (error) {
    status(
      `Generation stopped: ${error.message || String(error)} Existing downloads were kept.`,
    );
  } finally {
    busy = false;
    buttons.forEach((b) => (b.disabled = false));
  }
}
for (const key of Object.keys(sections))
  $(`#btn-gen-${key}`).addEventListener("click", () =>
    runGeneration(() => generateSectionFlow(key)),
  );
$("#btn-gen-all").addEventListener("click", () =>
  runGeneration(generateAllFlow),
);
