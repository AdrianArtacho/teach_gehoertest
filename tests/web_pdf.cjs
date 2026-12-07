/* Real, offline browser rendering plus independent PDF parsing.
 * Run npm run test:pdf (CHROME_EXECUTABLE and WEB_PDF_OUTPUT_DIR are optional).
 */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {
  PDFDocument,
  PDFName,
  PDFArray,
  decodePDFRawStream,
} = require("pdf-lib");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const root = path.resolve(__dirname, "..");
const output =
  process.env.WEB_PDF_OUTPUT_DIR || path.join(root, "OUT", "pdf-web");
const chrome =
  process.env.CHROME_EXECUTABLE ||
  (fs.existsSync("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    ? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    : undefined);

function pageContent(doc, page) {
  const contents = page.node.Contents();
  return (
    (contents instanceof PDFArray ? contents.asArray() : [contents])
      .map((ref) =>
        Buffer.from(
          decodePDFRawStream(doc.context.lookup(ref)).decode(),
        ).toString("latin1"),
      )
      .join("\n")
      // jsPDF initializes the second page with its previous line-width state;
      // svg2pdf establishes all drawing state inside the first saved-state block.
      .replace(/^[\s\S]*?\nq\n/, "q\n")
  );
}
(async () => {
  const browser = await chromium.launch({
    headless: true,
    ...(chrome ? { executablePath: chrome } : {}),
  });
  try {
    const page = await browser.newPage();
    const external = [],
      errors = [],
      requests = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.route("**/*", async (route) => {
      const url = new URL(route.request().url());
      if (url.protocol === "blob:") return route.continue();
      // Existing presentation CSS is unrelated to notation; no network is allowed.
      if (url.hostname === "cdn.tailwindcss.com")
        return route.fulfill({ body: "", contentType: "text/javascript" });
      if (url.origin !== "http://generator.test") {
        external.push(url.href);
        return route.abort();
      }
      requests.push(url.pathname);
      const file = path.resolve(
        root,
        "." +
          decodeURIComponent(
            url.pathname === "/" ? "/index.html" : url.pathname,
          ),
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
    await page.evaluate(() => defaultsReady);
    assert(
      !requests.some((url) => url.startsWith("/vendor/")),
      "XML-only startup must not load PDF dependencies",
    );
    const result = await page.evaluate(async () => {
      const check = (condition, message) => {
        if (!condition) throw new Error(message);
      };
      const reject = async (fn, pattern) => {
        let error;
        try {
          await fn();
        } catch (e) {
          error = e;
        }
        check(
          error && pattern.test(error.message),
          `Expected ${pattern}, got ${error?.message}`,
        );
      };
      check(
        document.getElementById("include-pdf").checked,
        "PDF should be enabled by default",
      );
      await reject(
        () => renderScorePages("<score-partwise><broken>"),
        /invalid|empty/i,
      );
      await reject(
        () => renderScorePages("<score-partwise/>"),
        /invalid|empty/i,
      );
      await reject(() => createPDF([]), /without score pages/i);
      const render = window.renderScorePages;
      const rendered = [];
      window.renderScorePages = async (xml) => {
        const pages = await render(xml);
        const source = new DOMParser().parseFromString(xml, "application/xml");
        const visibleNotes = source.querySelectorAll(
          'note:not([print-object="no"])',
        ).length;
        const svgDocs = pages.map((p) =>
          new DOMParser().parseFromString(p.svg, "image/svg+xml"),
        );
        const heads = svgDocs.reduce(
          (n, d) => n + d.querySelectorAll(".vf-notehead").length,
          0,
        );
        check(
          heads === visibleNotes,
          `Visible note/rest count changed: ${heads} versus ${visibleNotes}`,
        );
        check(
          pages.length === 1,
          "Each supplied worksheet must fit on one page",
        );
        for (const p of pages)
          check(
            !/#00000000|visibility="hidden"|opacity="0"/.test(p.svg),
            "Invisible answer geometry survived sanitation",
          );
        if (!visibleNotes) {
          check(
            !svgDocs[0].querySelector(
              ".vf-stavenote, .vf-stavetie, .vf-tuplet, .vf-beam",
            ),
            "Hidden rhythm decorations leaked",
          );
        }
        rendered.push({ pages, xml, visibleNotes, heads });
        return pages;
      };
      await generateAllFlow();
      check(
        downloads.size === 18,
        `Expected 18 downloads, received ${downloads.size}`,
      );
      const files = [];
      for (const [name, entry] of downloads) {
        const response = await fetch(entry.url);
        const data = new Uint8Array(await response.arrayBuffer());
        if (name.endsWith(".pdf"))
          check(
            new TextDecoder().decode(data.slice(0, 5)) === "%PDF-",
            `Invalid PDF download ${name}`,
          );
        files.push({ name, data: Array.from(data) });
      }
      // Encoded page breaks survive rendering and composition.
      const multiSource = new DOMParser().parseFromString(
        rendered[0].xml,
        "application/xml",
      );
      multiSource
        .querySelectorAll("part > measure")[2]
        .querySelector("print")
        .setAttribute("new-page", "yes");
      const multiPages = await render(
        new XMLSerializer().serializeToString(multiSource),
      );
      check(
        multiPages.length === 2,
        `Encoded page break produced ${multiPages.length} pages`,
      );
      const multiPDF = await createPDF([...multiPages, ...rendered[1].pages]);
      files.push({
        name: "multi-page-test.pdf",
        data: Array.from(new Uint8Array(await multiPDF.arrayBuffer())),
      });
      // Failed rendering must leave all previously published files usable.
      const previous = Array.from(downloads, ([name, entry]) => [
        name,
        entry.url,
      ]);
      window.renderScorePages = async () => {
        throw new Error("Deliberate rendering failure");
      };
      await reject(() => generateAllFlow(), /Deliberate rendering failure/);
      check(
        JSON.stringify(previous) ===
          JSON.stringify(
            Array.from(downloads, ([name, entry]) => [name, entry.url]),
          ),
        "Failed rendering replaced previous downloads",
      );
      // Invalidation can reuse already verified pages; only the expensive engraving is stubbed.
      window.renderScorePages = async () => rendered[0].pages;
      await generateScalesFlow();
      check(
        !downloads.has("Hoeren_arbeitsblatt.pdf") &&
          !downloads.has("Hoeren_loesungen.pdf"),
        "Single-section regeneration kept stale combined PDFs",
      );
      document.getElementById("include-pdf").checked = false;
      await generateScalesFlow();
      check(
        !downloads.has("Hoeren_scales.pdf") &&
          !downloads.has("Hoeren_scales_arbeitsblatt.pdf"),
        "XML-only generation retained stale section PDFs",
      );
      check(
        downloads.has("Hoeren_scales.musicxml"),
        "XML download disappeared",
      );
      window.renderScorePages = render;
      return {
        files,
        rendered: rendered.map(({ pages, visibleNotes, heads }) => ({
          pages,
          visibleNotes,
          heads,
        })),
      };
    });
    fs.mkdirSync(output, { recursive: true });
    // Remove this test's earlier prototype names so unsafe obsolete samples cannot linger.
    for (const name of fs.readdirSync(output))
      if (
        /^(scales|intervals|chords|rhythm)(_ab)?(-\d+)?\.(pdf|svg|png)$/.test(
          name,
        )
      )
        fs.unlinkSync(path.join(output, name));
    const pdfs = new Map();
    for (const file of result.files) {
      const data = Buffer.from(file.data);
      fs.writeFileSync(path.join(output, file.name), data);
      if (!file.name.endsWith(".pdf")) continue;
      const pdf = await PDFDocument.load(data, { throwOnInvalidObject: true });
      const expectedPages =
        file.name === "multi-page-test.pdf"
          ? 3
          : ["Hoeren_arbeitsblatt.pdf", "Hoeren_loesungen.pdf"].includes(
                file.name,
              )
            ? 4
            : 1;
      assert.equal(
        pdf.getPageCount(),
        expectedPages,
        `${file.name}: lost PDF pages`,
      );
      for (const p of pdf.getPages()) {
        const { width, height } = p.getSize();
        assert(
          width > 590 && width < 620 && height > 785 && height < 805,
          `${file.name}: source page dimensions changed`,
        );
        assert(
          p.node.Resources().lookup(PDFName.of("Font")).keys().length > 0,
          `${file.name}: missing text fonts`,
        );
        const content = pageContent(pdf, p);
        assert(
          /\bm\b/.test(content) && /\bTj\b/.test(content),
          `${file.name}: missing vector notation or text`,
        );
        const resources = p.node.Resources().lookup(PDFName.of("XObject"));
        assert(
          !resources || resources.keys().length === 0,
          `${file.name}: unexpected bitmap notation`,
        );
      }
      pdfs.set(file.name, pdf);
    }
    for (const [bundle, suffix] of [
      ["Hoeren_arbeitsblatt.pdf", "_arbeitsblatt"],
      ["Hoeren_loesungen.pdf", ""],
    ]) {
      const combined = pdfs.get(bundle);
      for (const [i, section] of [
        "scales",
        "intervals",
        "chords",
        "rhythm",
      ].entries()) {
        const individual = pdfs.get(`Hoeren_${section}${suffix}.pdf`);
        assert.equal(
          pageContent(combined, combined.getPages()[i]),
          pageContent(individual, individual.getPages()[0]),
          `${bundle}: wrong content/order on page ${i + 1}`,
        );
      }
    }
    for (const [i, rendered] of result.rendered.entries()) {
      const section = ["scales", "intervals", "chords", "rhythm"][
        Math.floor(i / 2)
      ];
      rendered.pages.forEach((p, index) =>
        fs.writeFileSync(
          path.join(
            output,
            `Hoeren_${section}${i % 2 ? "_arbeitsblatt" : ""}-${index + 1}.svg`,
          ),
          p.svg,
        ),
      );
    }
    assert.deepEqual(
      external,
      [],
      "PDF rendering requested external network resources",
    );
    assert.deepEqual(errors, [], "Uncaught browser errors");
    console.log(
      `Verified 8 scores, 10 downloadable vector PDFs, ordered 4-page bundles, hidden answers, 3-page composition, offline assets, lazy loading, and atomic UI failures. Samples: ${output}`,
    );
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
