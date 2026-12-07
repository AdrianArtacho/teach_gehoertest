/* Rebuild checked-in browser assets with npm ci && npm run build:vendor. */
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const root = path.resolve(__dirname, "..");
const files = {
  "opensheetmusicdisplay.min.js":
    "opensheetmusicdisplay/build/opensheetmusicdisplay.min.js",
  "opensheetmusicdisplay.LICENSE": "opensheetmusicdisplay/LICENSE",
  "opensheetmusicdisplay.third-party-LICENSE.txt":
    "opensheetmusicdisplay/build/opensheetmusicdisplay.min.js.LICENSE.txt",
  "jspdf.umd.min.js": "jspdf/dist/jspdf.umd.min.js",
  "jspdf.LICENSE": "jspdf/LICENSE",
  "svg2pdf.umd.min.js": "svg2pdf.js/dist/svg2pdf.umd.min.js",
  "svg2pdf.LICENSE": "svg2pdf.js/LICENSE",
};
fs.mkdirSync(path.join(root, "vendor"), { recursive: true });
const manifest = { packages: {}, sha256: {} };
// The OSMD bundle includes VexFlow even though its package only lists VexFlow
// as a build dependency. Include its notice and all transitive package notices.
function collectLicenses(name) {
  if (manifest.packages[name]) return;
  const directory = path.join(root, "node_modules", name);
  if (!fs.existsSync(directory)) return; // optional dependency not installed
  const pkg = JSON.parse(fs.readFileSync(path.join(directory, "package.json")));
  manifest.packages[name] = pkg.version;
  for (const file of fs.readdirSync(directory).sort())
    if (
      /^licen[cs]e(?:[.-]|$)/i.test(file) &&
      fs.statSync(path.join(directory, file)).isFile()
    )
      files[`licenses/${name.replace(/\//g, "__")}--${file}`] =
        `${name}/${file}`;
  for (const dependency of Object.keys({
    ...pkg.dependencies,
    ...pkg.optionalDependencies,
  }).sort())
    collectLicenses(dependency);
}
for (const name of ["opensheetmusicdisplay", "jspdf", "svg2pdf.js", "vexflow"])
  collectLicenses(name);
for (const [destination, source] of Object.entries(files)) {
  const contents = fs.readFileSync(path.join(root, "node_modules", source));
  fs.mkdirSync(path.dirname(path.join(root, "vendor", destination)), {
    recursive: true,
  });
  fs.writeFileSync(path.join(root, "vendor", destination), contents);
  manifest.sha256[destination] = crypto
    .createHash("sha256")
    .update(contents)
    .digest("hex");
}
// Font notices absent from the npm bundles are preserved with this build script.
for (const file of fs.readdirSync(path.join(__dirname, "licenses")).sort()) {
  const contents = fs.readFileSync(path.join(__dirname, "licenses", file));
  const destination = `licenses/${file}`;
  fs.writeFileSync(path.join(root, "vendor", destination), contents);
  manifest.sha256[destination] = crypto
    .createHash("sha256")
    .update(contents)
    .digest("hex");
}
fs.writeFileSync(
  path.join(root, "vendor", "manifest.json"),
  JSON.stringify(manifest, null, 2) + "\n",
);
console.log("Built pinned, self-hosted PDF renderer assets.");
