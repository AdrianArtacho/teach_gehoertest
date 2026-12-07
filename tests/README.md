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
```

If Google Chrome is installed at `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`, the test uses it automatically. Set `CHROME_EXECUTABLE` to use another installed Chrome/Chromium executable. Set `PLAYWRIGHT_MODULE` to an absolute module path when Playwright is managed outside this repository. The test can also use the Playwright bundled with the Codex desktop runtime on this Mac.

To retain the eight representative MusicXML outputs for schema validation or notation-app import:

```sh
WEB_TEST_OUTPUT_DIR=OUT/web-regression npm run test:web
```

The suite checks all 504 interval spelling combinations for natural/sharp/flat bases, all chord qualities and inversions, 100 rhythm seeds, exact scale alteration quotas, student/solution pairing, invalid input handling, persistent download links, failed-batch preservation, and the legacy-page redirect. Python and JavaScript use different seeded random generators; each implementation is reproducible, but their note sequences need not match.
