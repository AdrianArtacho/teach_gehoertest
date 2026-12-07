# Regression tests

Run the Python suite from the repository root after installing the CLI dependencies:

```sh
python -m unittest discover -s tests -v
```

The browser suite uses Playwright and tests the actual HTML, scripts, default-template loading, and download UI. It serves the repository through intercepted requests inside an isolated browser; it does not contact GitHub Pages.

```sh
npm install
npx playwright install chromium
npm run test:web
npm run test:pdf
```

If Google Chrome is installed at `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`, the test uses it automatically. Set `CHROME_EXECUTABLE` to use another installed Chrome/Chromium executable. Set `PLAYWRIGHT_MODULE` to an absolute module path when Playwright is managed outside this repository. The test can also use the Playwright bundled with the Codex desktop runtime on this Mac.

To retain the eight representative MusicXML outputs for schema validation or notation-app import:

```sh
WEB_TEST_OUTPUT_DIR=OUT/web-regression npm run test:web
```

The suite checks all 504 interval spelling combinations for natural/sharp/flat bases, all chord qualities and inversions, 100 rhythm seeds, exact scale alteration quotas, student/solution pairing, invalid input handling, persistent download links, failed-batch preservation, and the legacy-page redirect. Python and JavaScript use different seeded random generators; each implementation is reproducible, but their note sequences need not match.

## PDF export

The Python suite tests converter selection, settings, PDF validation, merging every
page in section order, stale PDF removal, and preservation of old outputs when
conversion fails. These tests use a controlled converter; they do not require
MuseScore. To check the actual installed application:

```sh
python uebungsblatt_cli.py --config uebungsblatt.yaml --pdf
```

The separate browser PDF suite uses the bundled notation renderer and converts
the actual generated scores to PDFs. It checks hidden-answer removal and download
publication, including failure handling and invalidation of old combined PDFs.
It also verifies multi-page composition and compares each combined PDF page with
its individual counterpart. Samples are saved to `OUT/pdf-web/`; set
`WEB_PDF_OUTPUT_DIR` to choose another output directory.
Visually review generated student and solution pages after changing renderer
dependencies, especially hidden ties, stems, accidentals, grand staffs, and page
breaks. Native MuseScore and browser engraving can differ.

The website's PDF libraries are checked into `vendor/` with their licenses and a
version/checksum manifest. Rebuild them from the pinned package lock with:

```sh
npm ci
npm run build:vendor
npm run test:pdf
```
