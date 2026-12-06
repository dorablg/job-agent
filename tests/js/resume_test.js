// Runs extension/resume.js + core.js under Node: node tests/js/resume_test.js <cv.json> <out.pdf>
// Checks the LaTeX-style CV: one page, valid PDF, links, master-CV choice; writes the PDF for the Python text check.
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const [cvFile, outFile] = process.argv.slice(2);
const ctx = { atob, btoa, crypto: globalThis.crypto, TextEncoder, TextDecoder, console };
vm.createContext(ctx);
for (const f of ["resume.js", "core.js"]) vm.runInContext(fs.readFileSync(__dirname + "/../../extension/" + f, "utf8"), ctx);
vm.runInContext("this.R = FLOUS_RESUME; this.F = FLOUS;", ctx);
const { R, F } = ctx;
const { cv, applicant } = JSON.parse(fs.readFileSync(cvFile, "utf8"));

const out = R.cvPdf(cv, applicant);
assert.strictEqual(out.pages, 1, "fits on one page");
const pdf = Buffer.from(out.b64, "base64").toString("latin1");
assert.ok(pdf.startsWith("%PDF-1.4") && pdf.trimEnd().endsWith("%%EOF"));
assert.ok(pdf.includes("/BaseFont /Times-Roman") && pdf.includes("/URI (mailto:dorra@example.com)"));
assert.ok(/startxref\n(\d+)\n/.test(pdf) && pdf.slice(+pdf.match(/startxref\n(\d+)\n/)[1]).startsWith("xref"), "xref offset");
fs.writeFileSync(outFile, Buffer.from(out.b64, "base64"));

// a long CV still renders (several pages, never cut)
const long = { ...cv, experience: Array(12).fill(cv.experience[0]) };
assert.ok(R.cvPdf(long, applicant).pages >= 2);
// accents and odd characters never break the file
assert.deepStrictEqual(Array.from(R.codes("é – ’ → €")), [233, 32, 150, 32, 146, 32, 45, 62, 32, 69, 85, 82]);

// the extension picks the right master CV when a posting has no tailored one
const D = { applicant, base_cvs: { ai: { name: "AI" }, ops: { name: "OPS" }, research: { name: "RES" } } };
assert.strictEqual(F.cvFor(D, { title: "KYC Operations Analyst", type: "job" }).name, "OPS");
assert.strictEqual(F.cvFor(D, { title: "Junior ML Engineer", type: "job" }).name, "AI");
assert.strictEqual(F.cvFor(D, { title: "AI Safety Fellowship", type: "fellowship" }).name, "RES");
assert.strictEqual(F.cvFor(D, { title: "x", ai: { ats_cv: { name: "Tailored" } } }).name, "Tailored");
const letter = R.letterPdf("Dear team,\n\nI resolve PayPal Europe cases.\n\nDorra", applicant);
assert.strictEqual(letter.pages, 1);
console.log("resume.js OK");
