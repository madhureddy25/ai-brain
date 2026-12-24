// Small helpers for both documents: a tiny markup (**bold**, *italic*, `code`, [text](url), ==check this==) and tables with three lines.
const fs = require("fs"), d = require("docx");
const FONT = "Times New Roman", HEAD = "Arial", MONO = "Courier New", INK = "1B2430", SOFT = "5A6572", BLUE = "1F4E8C";
process.chdir(__dirname);
const N = JSON.parse(fs.readFileSync("numbers.json"));
const WIDTH = 9638;                                             // A4 with 2 cm margins, in twentieths of a point
function runs(text, base = {}) {
  const out = [], re = /(\*\*(.+?)\*\*|==(.+?)==|\*(.+?)\*|`(.+?)`|\[([^\]]+)\]\((https?:[^)]+)\))/g; let at = 0, m;
  const add = (t, o = {}) => t && out.push(new d.TextRun({ text: t, ...base, ...o }));
  while ((m = re.exec(text))) {
    add(text.slice(at, m.index)); at = re.lastIndex;
    if (m[2]) out.push(...runs(m[2], { ...base, bold: true })); else if (m[3]) add(m[3], { highlight: "yellow" }); else if (m[4]) out.push(...runs(m[4], { ...base, italics: true }));
    else if (m[5]) add(m[5], { font: MONO, size: (base.size || 22) - 3 }); else out.push(new d.ExternalHyperlink({ link: m[7], children: [new d.TextRun({ text: m[6], ...base, color: BLUE, underline: {} })] }));
  }
  add(text.slice(at)); return out;
}
const p = (text, o = {}) => new d.Paragraph({ children: runs(text, o.run), alignment: o.align || d.AlignmentType.JUSTIFIED, spacing: { after: o.after ?? 120, before: o.before ?? 0, line: o.line ?? 264 }, keepNext: o.keepNext, keepLines: o.keepLines, indent: o.indent, style: o.style });
const left = (text, o = {}) => p(text, { align: d.AlignmentType.LEFT, ...o });
const h1 = t => new d.Paragraph({ heading: d.HeadingLevel.HEADING_1, children: [new d.TextRun(t)] });
const h2 = t => new d.Paragraph({ heading: d.HeadingLevel.HEADING_2, children: [new d.TextRun(t)] });
const li = (text, ref = "dash", o = {}) => new d.Paragraph({ children: runs(text), numbering: { reference: ref, level: 0 }, spacing: { after: o.after ?? 60, line: 260 }, alignment: d.AlignmentType.LEFT });
const cap = (label, text, o = {}) => new d.Paragraph({ children: [new d.TextRun({ text: label + " ", bold: true, size: 19 }), ...runs(text, { size: 19 })], alignment: d.AlignmentType.LEFT, spacing: { before: o.before ?? 60, after: o.after ?? 200, line: 240 }, keepNext: o.keepNext, keepLines: true, style: "Caption" });
function fig(file, label, text, alt) {
  const b = fs.readFileSync(file), w = b.readUInt32BE(16), h = b.readUInt32BE(20), inches = Math.min(w / 600, 6.69), px = Math.round(inches * 96);
  return [new d.Paragraph({ children: [new d.ImageRun({ type: "png", data: b, transformation: { width: px, height: Math.round(px * h / w) }, altText: { title: label, description: alt, name: label } })], alignment: d.AlignmentType.CENTER, spacing: { before: 160, after: 60 }, keepNext: true }), cap(label, text)];
}
const line = (size, color = "1B2430") => ({ style: d.BorderStyle.SINGLE, size, color }), none = { style: d.BorderStyle.NONE, size: 0, color: "FFFFFF" };
function table(widths, head, rows, o = {}) {
  const total = widths.reduce((a, b) => a + b, 0), w = widths.map(x => Math.round(x * WIDTH / total)); w[w.length - 1] += WIDTH - w.reduce((a, b) => a + b, 0);
  const right = new Set(o.right || []), size = o.size || 18;
  const cell = (t, i, top, bottom, bold, keepNext) => new d.TableCell({ width: { size: w[i], type: d.WidthType.DXA }, borders: { top, bottom, left: none, right: none }, margins: { top: 50, bottom: 50, left: i ? 70 : 20, right: 70 }, verticalAlign: d.VerticalAlign.TOP,
    children: String(t).split("|").map(x => new d.Paragraph({ children: runs(x, { size, bold }), alignment: right.has(i) ? d.AlignmentType.RIGHT : d.AlignmentType.LEFT, spacing: { after: 0, line: 236 }, keepNext })) });
  const last = rows.length - 1;
  return new d.Table({ width: { size: WIDTH, type: d.WidthType.DXA }, columnWidths: w, rows: [
    new d.TableRow({ tableHeader: true, cantSplit: true, children: head.map((t, i) => cell(t, i, line(10), line(6), true, true)) }),
    ...rows.map((r, j) => new d.TableRow({ cantSplit: true, children: r.map((t, i) => cell(t, i, none, j === last ? line(10) : line(2, "D5DAE0"), undefined, o.whole !== false && j !== last)) }))] });
}
const gap = (after = 160) => new d.Paragraph({ children: [], spacing: { before: 0, after, line: 120 } });
function build(file, title, subject, children, foot) {
  const head = (size, before, after) => ({ run: { font: HEAD, size, bold: true, color: INK }, paragraph: { spacing: { before, after }, keepNext: true, keepLines: true } });
  const doc = new d.Document({ title, subject, creator: "B. Madhu Reddy", description: subject, styles: { default: { document: { run: { font: FONT, size: 22, color: INK } }, title: { run: { font: HEAD, size: 34, bold: true, color: INK }, paragraph: { alignment: d.AlignmentType.LEFT, spacing: { before: 0, after: 160 }, keepNext: true } },
    heading1: head(26, 320, 120), heading2: head(22, 220, 80) }, paragraphStyles: [{ id: "Caption", name: "caption", basedOn: "Normal", next: "Normal", quickFormat: true, run: { font: FONT, size: 19, color: INK } }] },
    numbering: { config: [{ reference: "dash", levels: [{ level: 0, format: d.LevelFormat.BULLET, text: "\u2013", alignment: d.AlignmentType.LEFT, style: { paragraph: { indent: { left: 340, hanging: 240 } } } }] },
      ...["one", "two", "three", "four"].map(reference => ({ reference, levels: [{ level: 0, format: d.LevelFormat.DECIMAL, text: "%1.", alignment: d.AlignmentType.LEFT, style: { paragraph: { indent: { left: 400, hanging: 400 } } } }] })),
      { reference: "ref", levels: [{ level: 0, format: d.LevelFormat.DECIMAL, text: "[%1]", alignment: d.AlignmentType.LEFT, style: { paragraph: { indent: { left: 480, hanging: 480 } }, run: { size: 19 } } }] }] },
    sections: [{ properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1134, bottom: 1134, left: 1134, right: 1134 } } },
      footers: { default: new d.Footer({ children: [new d.Paragraph({ children: [new d.TextRun({ text: foot + "     ", size: 16, color: SOFT, font: HEAD }), new d.TextRun({ children: [d.PageNumber.CURRENT], size: 16, color: SOFT, font: HEAD })], alignment: d.AlignmentType.CENTER })] }) }, children }] });
  return d.Packer.toBuffer(doc).then(b => fs.writeFileSync("../" + file, b));
}
const ref = t => new d.Paragraph({ children: runs(t, { size: 19 }), numbering: { reference: "ref", level: 0 }, spacing: { after: 50, line: 232 }, alignment: d.AlignmentType.LEFT });
const title = t => new d.Paragraph({ heading: d.HeadingLevel.TITLE, children: [new d.TextRun(t)] });
module.exports = { d, N, p, left, h1, h2, li, cap, fig, table, gap, build, ref, title, runs, SOFT, HEAD };
