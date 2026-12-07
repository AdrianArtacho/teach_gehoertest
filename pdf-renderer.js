/* Self-hosted MusicXML -> SVG -> vector PDF. No renderer is loaded until requested. */
(function () {
  "use strict";
  const assetBase = new URL("vendor/", document.currentScript.src);
  let dependencies;
  function loadScript(name) {
    return new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = new URL(name, assetBase).href;
      script.onload = resolve;
      script.onerror = () => {
        script.remove();
        reject(
          new Error(
            `Could not load the PDF renderer (${name}). Please reload and try again.`,
          ),
        );
      };
      document.head.append(script);
    });
  }
  async function loadDependencies() {
    if (!dependencies)
      dependencies = (async () => {
        if (!window.opensheetmusicdisplay)
          await loadScript("opensheetmusicdisplay.min.js");
        if (!window.jspdf) await loadScript("jspdf.umd.min.js");
        if (!window.jspdf.jsPDF.API.svg) await loadScript("svg2pdf.umd.min.js");
      })().catch((error) => {
        dependencies = null;
        throw error;
      });
    return dependencies;
  }
  function stagingArea() {
    const element = document.createElement("div");
    // Keep measurable geometry while placing the temporary score outside the viewport.
    element.style.cssText =
      "position:absolute;left:-100000px;top:0;width:1000px;pointer-events:none;background:white";
    element.setAttribute("aria-hidden", "true");
    document.body.append(element);
    return element;
  }
  function readXML(xml) {
    if (typeof xml !== "string" || !xml.trim())
      throw new Error("PDF rendering requires MusicXML text.");
    const doc = new DOMParser().parseFromString(xml, "application/xml");
    if (
      doc.querySelector("parsererror") ||
      doc.documentElement.localName !== "score-partwise" ||
      !doc.querySelector("part > measure > note")
    )
      throw new Error("Cannot render PDF: invalid or empty partwise MusicXML.");
    // OSMD does not consistently inherit print-object from notations. Playback ties
    // also recreate visible arcs. Remove these only from this disposable render copy.
    for (const note of doc.querySelectorAll('note[print-object="no"]'))
      for (const child of Array.from(note.children))
        if (["notations", "tie", "beam", "lyric"].includes(child.localName))
          child.remove();
    for (const hidden of doc.querySelectorAll('notations[print-object="no"]'))
      hidden.remove();
    return doc;
  }
  function pageSize(doc) {
    const number = (selector) =>
      Number(doc.querySelector(selector)?.textContent);
    const scale =
      number("defaults > scaling > millimeters") /
      number("defaults > scaling > tenths");
    const widthMm = number("defaults > page-layout > page-width") * scale;
    const heightMm = number("defaults > page-layout > page-height") * scale;
    return Number.isFinite(widthMm) &&
      Number.isFinite(heightMm) &&
      widthMm >= 100 &&
      heightMm >= 100 &&
      widthMm <= 1000 &&
      heightMm <= 1000
      ? { widthMm, heightMm }
      : { widthMm: 210, heightMm: 297 };
  }
  function transparent(color) {
    return (
      color === "none" ||
      color === "transparent" ||
      /^rgba\([^)]*,\s*0(?:\.0+)?\s*\)$/.test(color) ||
      /^#[0-9a-f]{6}00$/i.test(color)
    );
  }
  function removeInvisibleGeometry(svg) {
    // svg2pdf does not reliably honor 8-digit color alpha. Hidden answers MUST be
    // physically absent from the returned SVG and PDF, not merely transparent.
    const elements = Array.from(svg.querySelectorAll("*"));
    const hidden = [];
    for (const element of elements) {
      const style = getComputedStyle(element);
      if (
        style.display === "none" ||
        style.visibility === "hidden" ||
        style.visibility === "collapse" ||
        Number(style.opacity) === 0
      ) {
        hidden.push(element);
      } else if (
        [
          "path",
          "rect",
          "circle",
          "ellipse",
          "line",
          "polyline",
          "polygon",
          "text",
          "use",
        ].includes(element.localName)
      ) {
        const noFill =
          transparent(style.fill) || Number(style.fillOpacity) === 0;
        const noStroke =
          transparent(style.stroke) ||
          Number(style.strokeOpacity) === 0 ||
          Number.parseFloat(style.strokeWidth) === 0;
        if (noFill && noStroke) hidden.push(element);
      }
    }
    hidden.forEach((element) => element.remove());
    // Prune empty note groups too, so rendered pages contain only visible prompts.
    for (const element of Array.from(svg.querySelectorAll("g")).reverse())
      if (!element.children.length && !element.textContent.trim())
        element.remove();
  }
  /** Render once; reuse these independent pages for section and combined PDFs. */
  async function renderScorePages(xml) {
    const doc = readXML(xml);
    const size = pageSize(doc);
    await loadDependencies();
    const container = stagingArea();
    try {
      const osmd = new opensheetmusicdisplay.OpenSheetMusicDisplay(container, {
        backend: "svg",
        autoResize: false,
        newSystemFromXML: true,
        newPageFromXML: true,
        drawHiddenNotes: false,
        drawPartNames: false,
        drawPartAbbreviations: false,
        drawTitle: true,
        drawSubtitle: true,
      });
      osmd.setLogLevel("error");
      osmd.setCustomPageFormat(size.widthMm, size.heightMm);
      // These worksheet templates have five generously spaced systems per page.
      // Honor their line breaks and leave writing room instead of compacting them.
      const staves = Math.max(
        1,
        ...Array.from(
          doc.querySelectorAll("attributes > staves"),
          (node) => Number(node.textContent) || 1,
        ),
      );
      osmd.EngravingRules.MinimumDistanceBetweenSystems = staves > 1 ? 7 : 19;
      osmd.EngravingRules.LastSystemMaxScalingFactor = 100;
      await osmd.load(new XMLSerializer().serializeToString(doc));
      osmd.render();
      const svgs = Array.from(container.querySelectorAll("svg"));
      if (!svgs.length || !svgs.some((svg) => svg.querySelector("path")))
        throw new Error("The music renderer produced no notation.");
      return svgs.map((svg) => {
        removeInvisibleGeometry(svg);
        svg.setAttribute("xmlns", "http://www.w3.org/2000/svg");
        return { svg: new XMLSerializer().serializeToString(svg), ...size };
      });
    } catch (error) {
      throw new Error(`Could not render the MusicXML as PDF: ${error.message}`);
    } finally {
      container.remove();
    }
  }
  /** Combine ordered pages from one or several scores into one vector PDF. */
  async function createPDF(pages, { title = "Hören und Notieren" } = {}) {
    if (!Array.isArray(pages) || !pages.length)
      throw new Error("Cannot create a PDF without score pages.");
    for (const page of pages)
      if (
        !page ||
        typeof page.svg !== "string" ||
        !Number.isFinite(page.widthMm) ||
        !Number.isFinite(page.heightMm) ||
        page.widthMm <= 0 ||
        page.heightMm <= 0
      )
        throw new Error("Invalid score page for PDF export.");
    await loadDependencies();
    const container = stagingArea();
    try {
      const format = (p) => ({
        orientation: p.widthMm > p.heightMm ? "landscape" : "portrait",
        format: [p.widthMm, p.heightMm],
      });
      const pdf = new jspdf.jsPDF({
        unit: "mm",
        compress: true,
        ...format(pages[0]),
      });
      pdf.setProperties({ title, creator: "Gehörtest generator" });
      for (const [index, page] of pages.entries()) {
        const document = new DOMParser().parseFromString(
          page.svg,
          "image/svg+xml",
        );
        if (
          document.querySelector("parsererror") ||
          document.documentElement.localName !== "svg"
        )
          throw new Error("Invalid rendered SVG page.");
        const svg = window.document.importNode(document.documentElement, true);
        container.replaceChildren(svg);
        if (index) pdf.addPage(format(page).format, format(page).orientation);
        await pdf.svg(svg, {
          x: 0,
          y: 0,
          width: page.widthMm,
          height: page.heightMm,
        });
      }
      return pdf.output("blob");
    } catch (error) {
      throw new Error(`Could not create the PDF: ${error.message}`);
    } finally {
      container.remove();
    }
  }
  window.renderScorePages = renderScorePages;
  window.createPDF = createPDF;
})();
