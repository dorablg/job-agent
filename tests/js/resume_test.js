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
const long = { ...cv, experience: Array.from({ length: 12 }, (_, i) => ({ ...cv.experience[0], company: `Company ${i}` })) };
assert.ok(R.cvPdf(long, applicant).pages >= 2);
// accents and odd characters never break the file
assert.deepStrictEqual(Array.from(R.codes("é – ’ → €")), [233, 32, 150, 32, 146, 32, 45, 62, 32, 69, 85, 82]);

// the extension picks the right master CV when a posting has no tailored one
const D = { applicant, base_cvs: { ai: { name: "AI" }, ops: { name: "OPS" }, research: { name: "RES" } } };
assert.strictEqual(F.cvFor(D, { title: "KYC Operations Analyst", type: "job" }).name, "OPS");
assert.strictEqual(F.cvFor(D, { title: "Junior ML Engineer", type: "job" }).name, "AI");
assert.strictEqual(F.cvFor(D, { title: "AI Safety Fellowship", type: "fellowship" }).name, "RES");
assert.strictEqual(F.cvFor(D, { title: "x", ai: { ats_cv: { name: "Tailored" } } }).name, "Tailored");
const DV = { ...D, living_profile: { version: "v2" } };   // kits from an older profile are never attached
assert.strictEqual(F.cvFor(DV, { title: "KYC Operations Analyst", ai: { ats_cv: { name: "Old" }, profile_v: "v1" } }).name, "OPS");
assert.strictEqual(F.cvFor(DV, { title: "x", ai: { ats_cv: { name: "New" }, profile_v: "v2" } }).name, "New");
const letter = R.letterPdf("Dear team,\n\nI resolve PayPal Europe cases.\n\nDorra", applicant);
assert.strictEqual(letter.pages, 1);
// the autofill sees her exact history; studies in progress only where the student rule allows them
const H = { applicant, student_no: "JOB", student_yes: "She IS a student", history: { work: [{ title: "Fellow", start: "2026-11", current: true }],
  education: [{ school: "Polytechnique", in_progress: true }, { school: "ISIMa", in_progress: false }] } };
const page = { title: "Data Analyst", text: "Apply", host: "x.com", url: "https://x.com" };
const job = F.buildPrompt(H, { title: "Data Analyst", kind: "job", category: "" }, page, []);
assert.ok(job.includes('"school":"ISIMa"') && !job.includes("Polytechnique") && job.includes('"start":"2026-11"'));
const intern = F.buildPrompt(H, { title: "AI Intern", kind: "internship", category: "" }, { ...page, title: "AI Intern" }, []);
assert.ok(intern.includes("Polytechnique"));
console.log("resume.js OK");
