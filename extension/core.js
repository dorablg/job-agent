/* Flous Apply Assistant — shared logic (used by background.js; no browser-extension APIs in here so it can be tested in a page). */
var FLOUS = (function () {
  const DASHBOARD = "https://dorablg.github.io/job-agent/";
  const MODELS = ["gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-flash-latest"];

  /* ---------- dashboard data (same encryption as the website) ---------- */
  const b64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
  async function fetchBlob() {
    const res = await fetch(DASHBOARD + "?t=" + Date.now(), { cache: "no-store", credentials: "omit" });
    if (!res.ok) throw new Error(`Dashboard unreachable (HTTP ${res.status})`);
    const m = (await res.text()).match(/const BLOB = (\{[^\n]*?\});/);
    if (!m) throw new Error("Could not read the dashboard page");
    const blob = JSON.parse(m[1]);
    if (!blob.salt || !blob.iv || !blob.ct || !(blob.iter >= 100000)) throw new Error("Unexpected dashboard format");
    return blob;
  }
  /* non-extractable AES key: the extension keeps this, never the password */
  async function deriveKey(password, blob) {
    const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(password), "PBKDF2", false, ["deriveKey"]);
    return crypto.subtle.deriveKey({ name: "PBKDF2", salt: b64(blob.salt), iterations: blob.iter, hash: "SHA-256" },
      key, { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
  }
  async function decryptBlob(aes, blob) {
    let plain;
    try { plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv: b64(blob.iv) }, aes, b64(blob.ct)); }
    catch (e) { throw new Error("Wrong dashboard password"); }
    return JSON.parse(new TextDecoder().decode(plain));
  }
  async function loadDashboard(password) {
    const blob = await fetchBlob();
    return decryptBlob(await deriveKey(password, blob), blob);
  }

  /* ---------- which listing is this page about? ---------- */
  const norm = s => String(s || "").toLowerCase().replace(/[^a-z0-9à-ÿ]+/g, " ").trim();
  function matchListing(D, page) {
    const host = norm(page.host), text = norm(page.title + " " + page.text.slice(0, 6000)), url = page.url || "";
    let best = null, bestScore = 0;
    for (const r of D.listings || []) {
      let s = 0;
      if (r.url && url && (url.startsWith(r.url) || r.url.startsWith(url.split("?")[0]))) s += 10;
      const co = norm(r.company);
      if (co && co.length > 2 && (host.includes(co.replace(/ /g, "")) || text.includes(co))) s += 3;
      const t = norm(r.title).replace(/\b(hackathon|remote|hybrid|m f d|f m x)\b/g, "").trim();
      if (t && t.length > 5 && text.includes(t)) s += 4;
      else {
        const words = t.split(" ").filter(w => w.length > 3);
        if (words.length && words.filter(w => text.includes(w)).length / words.length >= 0.8) s += 2;
      }
      if (s > bestScore) { best = r; bestScore = s; }
    }
    return bestScore >= 5 ? best : null;
  }

  /* ---------- student rule (same as the agent) ---------- */
  function studentRule(D, listing, page) {
    const studentKinds = ["internship", "fellowship", "event"];
    const title = (listing && listing.title) || page.title || "";
    const looksStudent = /intern|internship|stage|tirocinio|working student|werkstudent|student|scholarship|fellowship|summer school|exchange|hackathon|volunteer|ambassador/i.test(title + " " + page.text.slice(0, 1500));
    const isStudent = listing ? (studentKinds.includes(listing.kind) || /working student|werkstudent|student|intern/i.test(title) ||
                                 ((D.student_rules || {})[listing.category] || "").startsWith("She IS")) : looksStudent;
    return isStudent ? (D.student_yes || "She IS a student: mention her engineering degree in progress at École Polytechnique de Sousse.")
                     : (D.student_no || "This is a JOB application: do not mention that she is currently a student.");
  }

  /* her exact history for forms (from cv/profile.yaml); studies in progress only when the student rule allows */
  function historyFor(D, studentOk) {
    const h = D.history || {};
    return { ...h, education: (h.education || []).filter(e => studentOk || !e.in_progress) };
  }

  /* ---------- the AI writes the answers ---------- */
  function buildPrompt(D, listing, page, fields) {
    const A = D.applicant || {};
    const ai = (listing && listing.ai) || {};
    const job = listing ? `${listing.title} at ${listing.company || "(see page)"} — ${listing.location || ""}\n${(listing.description || "").slice(0, 4000)}`
                        : `${page.title}\n${page.text.slice(0, 6000)}`;
    const qa = (ai.screening_answers || []).map(x => `Q: ${x.question}\nA: ${x.answer}`).join("\n\n");
    const f = fields.map(x => ({ id: x.id, type: x.type, question: x.label.slice(0, 300), required: x.required,
      options: x.options && x.options.length ? x.options.slice(0, 40) : undefined, current: x.value || undefined }));
    return `You fill in an online application form for Dorra Bouallegue. She will review it and click Submit herself.

STUDENT RULE (very important): ${studentRule(D, listing, page)}

HER PROFILE: ${D.profile || ""}
HER CONTACT DETAILS: ${JSON.stringify(A)}
HER EXACT HISTORY (JSON, newest first; dates as YYYY-MM; current: true means "I currently work / study here"):
${JSON.stringify(historyFor(D, studentRule(D, listing, page) !== D.student_no))}
HER CV (the ONLY source of facts — never invent employers, degrees, dates, numbers, skills or tools):
"""${(D.cv || "").slice(0, 9000)}"""
${ai.cover_letter ? `\nCOVER LETTER ALREADY WRITTEN FOR THIS POSTING:\n"""${ai.cover_letter}"""` : ""}
${qa ? `\nANSWERS ALREADY WRITTEN FOR THIS POSTING:\n${qa}` : ""}

THE OPPORTUNITY:
"""${job}"""

THE FORM FIELDS (JSON):
${JSON.stringify(f)}

RULES:
- "Describe a time when..." / behavioural questions: describe the REAL type of situation she handles (from the CV) in general,
  honest terms ("At PayPal Europe I regularly investigate...") — never invent a specific incident, customer, number or outcome.
- Contact fields: use her contact details exactly. Full name = first + last name. Country: Tunisia. City: Sousse.
  Portfolio / personal website fields: her portfolio link. GitHub fields: her GitHub. LinkedIn fields: her LinkedIn.
- Work-experience and education sections (job title, company, employer, school, degree, field of study, start / end
  month and year, "I currently work here", description): copy them from HER EXACT HISTORY, one entry per role, in the
  same order. Never merge two roles, never change a date, never mark an ended role as current. Split a degree into
  degree type + field when the form asks (e.g. "Bachelor's" + "Computer Science"). Leave GPA / grade empty.
  When the form has fewer slots than entries, fill the newest and most relevant ones; note the rest for her.
- Skills fields: only skills from HER EXACT HISTORY "skills", most relevant to the posting first.
- Text questions (why us, motivation, experience, projects, strengths): specific, first person, 60-150 words, true facts from the CV,
  using the posting's words where they truthfully apply. Cover letter fields: the cover letter (or a new one, 250-350 words).
- Select / radio fields: the value MUST be exactly one of the given options. Checkbox groups: list the options to tick.
- Work authorization: she is a Tunisian citizen living in Tunisia. For on-site roles in the EU / UK / Gulf / elsewhere she is NOT
  currently authorized and WOULD need visa sponsorship (answer truthfully). For remote-from-Tunisia roles she needs no visa.
- Notice period / availability: use her details ("2 weeks" unless the details say otherwise). Start date: as soon as possible.
- Languages: Arabic native, French advanced, English C1 (IELTS 7), Italian elementary. Years of experience: about 1 year
  professional (PayPal through Transcom, Sep 2025 - Sep 2026) plus internships and the current research fellowship.
- Current job title / current employer: her current title in the contact details (the PayPal job has ENDED).
- Salary questions: if free text, write "Open to discuss, in line with the market for this level". If a NUMBER is required,
  leave it empty and add a note for her.
- Gender, ethnicity, race, disability, veteran, sexual orientation (equal-opportunity questions): choose the option meaning
  "prefer not to say / decline to self-identify" if it exists, otherwise leave empty.
- Consent, privacy policy, terms, "I confirm/certify", data-processing or marketing checkboxes: NEVER tick — leave for her.
- "How did you hear about us": "Online job board" (or the closest option).
- Unknown personal facts (date of birth, ID numbers, references' details, exact grades): leave empty and add a note.
- File upload fields: put "cv" for resume/CV, "cover_letter" for cover letter / motivation letter uploads, "" for anything else.

Return ONLY JSON: {"answers": [{"id": "<field id>", "value": "<text, or the exact option, or a list of options for checkbox groups>"}],
"notes": ["things she must check or fill herself, max 6 short items"]}`;
  }

  async function ask(geminiKey, prompt) {
    let err = "";
    for (const m of MODELS) {
      try {
        const res = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${m}:generateContent`, {
          method: "POST", headers: { "Content-Type": "application/json", "x-goog-api-key": geminiKey },
          body: JSON.stringify({ contents: [{ parts: [{ text: prompt }] }], generationConfig: { temperature: 0.4, responseMimeType: "application/json" } })
        });
        if (!res.ok) { err = `${m}: HTTP ${res.status}`; if ([400, 404, 429, 500, 503].includes(res.status)) continue; break; }
        const j = await res.json();
        const txt = j.candidates[0].content.parts.map(p => p.text || "").join("").replace(/^```(json)?|```$/gm, "").trim();
        const out = JSON.parse(txt);
        return Array.isArray(out) ? { answers: out, notes: [] } : out;
      } catch (e) { err = String(e); }
    }
    throw new Error("The free AI is busy (" + err + "). Try again in a minute.");
  }

  /* ---------- which master CV and letter strategy (same rules as agent/writing.py and the dashboard) ---------- */
  const W_RESEARCH = /\b(research|safety|alignment|fellow(ship)?|phd|lab|scholar|summer school)\b/i;
  const W_AI = /\b(ai|ml|machine learning|data|software|engineer(ing)?|developer|python|llm|nlp|computer vision)\b/i;
  const W_OPS = /\b(fintech|payments?|kyc|aml|disputes?|operations|support|customer|onboarding|compliance|risk)\b/i;
  const typeOf = r => (r && r.type) || "job";
  function masterFor(r) {
    const typ = typeOf(r), title = (r && r.title) || "";
    if (["fellowship", "scholarship", "conference"].includes(typ) || (typ !== "job" && W_RESEARCH.test(title))) return "research";
    if (W_OPS.test(title) && !/\b(ml|ai|machine learning|data scientist|engineer)\b/i.test(title)) return "ops";
    if (["🤖", "📊", "💻", "🔬", "🎓"].some(c => String((r && r.category) || "").startsWith(c)) || W_AI.test(title)) return "ai";
    return "ops";
  }
  function strategyFor(r, master) {
    const typ = typeOf(r);
    if (typ === "scholarship") return /master|msc|m\.sc|degree|graduate/i.test((r && r.title) || "") ? "masters" : "fellowship";
    if (["fellowship", "conference", "mobility"].includes(typ)) return typ;
    return master === "ops" ? "fintech" : "job";
  }

  /* ---------- PDFs: LaTeX-style CV and cover letter (extension/resume.js) ---------- */
  /* the tailored CV for this posting, else the right master CV built from her current profile */
  /* a kit is only used if it was written from her CURRENT profile (dates, roles and titles change) */
  function kitFresh(D, listing) {
    const ai = listing && listing.ai, v = (D.living_profile || {}).version;
    return !!(ai && ai.ats_cv && typeof ai.ats_cv === "object" && (!v || ai.profile_v === v));
  }
  function cvFor(D, listing, page) {
    if (kitFresh(D, listing)) return FLOUS_RESUME.lockCv(listing.ai.ats_cv, D.base_cvs, listing.ai.student_ok === true);
    const r = listing || { title: (page && page.title) || "" };
    const base = (D.base_cvs || {})[masterFor(r)] || Object.values(D.base_cvs || {})[0];
    if (base) return base;
    const A = D.applicant || {};   // very old dashboard data: plain CV text
    return { name: `${A.first_name || ""} ${A.last_name || ""}`.trim(), summary: (D.cv || "").slice(0, 3000) };
  }
  function cvPdf(D, listing, page) { return FLOUS_RESUME.cvPdf(cvFor(D, listing, page), D.applicant || {}).b64; }
  function letterPdf(D, text) { return FLOUS_RESUME.letterPdf(text, D.applicant || {}).b64; }

  /* ---------- claim check (same rules as the dashboard's Final check) ---------- */
  const wNorm = s => String(s || "").toLowerCase().replace(/[^\p{L}\p{N}_%.,]+/gu, " ").replace(/\s+/g, " ").trim();
  const wNums = s => new Set((wNorm(s).match(/(?<![\w.])\d+(?:[.,]\d+)*%?/g) || []).map(n => n.replace(/[.,]$/, "").replaceAll(",", "")));
  const L = v => Array.isArray(v) ? v.map(x => typeof x === "object" && x ? Object.values(x).join(" — ") : String(x)) : (v ? [String(v)] : []);
  function kitCheck(D, r, ai, studentOk) {
    const A = D.applicant || {}, Wr = D.writing || {}, cv = ai.ats_cv || null, letter = ai.cover_letter || "";
    const name = A.first_name ? `${A.first_name} ${A.last_name || ""}`.trim() : "";
    const src = [D.profile, D.cv, r.title, r.company, r.description].join("\n"), srcN = wNorm(src), nums = wNums(src);
    const ph = new RegExp(Wr.placeholder || String.raw`\[[^\]\n]{2,40}\]`, "gi"), study = new RegExp(Wr.study || "polytech", "i");
    const texts = {};
    if (letter) texts["Cover letter"] = letter;
    (Array.isArray(ai.screening_answers) ? ai.screening_answers : []).forEach((a, i) => { if (a && a.answer) texts[`Answer ${i + 1}`] = String(a.answer); });
    if (cv) {
      texts["CV summary"] = `${cv.summary || ""} ${cv.headline || ""}`;
      (cv.experience || []).forEach(e => { if (e && typeof e === "object") texts[`CV · ${e.company || ""}`] = L(e.bullets).join(" ") + " " + (e.dates || ""); });
      (cv.projects || []).forEach(p => { if (p && typeof p === "object") texts[`CV · ${p.name || ""}`] = L(p.bullets).join(" "); });
    }
    const issues = [], add = (level, where, what, why) => issues.push({ level, where, what, why });
    for (const [where, t] of Object.entries(texts)) {
      const low = t.toLowerCase();
      for (const n of wNums(t)) if (n && !nums.has(n) && !/^20[2-3]\d$/.test(n) && !["0", "1", "2"].includes(n)) add("error", where, n, "number not in your profile, CV or the posting");
      for (const m of t.matchAll(ph)) add("error", where, m[0], "placeholder left in the text");
      for (const b of Wr.banned || []) if (low.includes(b)) add("warn", where, b, "generic phrase: say something specific instead");
      if (!studentOk && study.test(t)) add("error", where, t.match(study)[0], "job application: don't mention studies in progress");
      for (const [pid, terms] of Object.entries(Wr.pending_terms || {})) for (const term of terms)
        if (new RegExp(String.raw`\b` + term.replace(/[.*+?^${}()|[\]\\]/g, String.raw`\$&`) + String.raw`\b`).test(t)) add("error", where, term, `unconfirmed fact (${pid})`);
    }
    for (const e of (cv && cv.experience) || []) {
      const company = e && typeof e === "object" ? String(e.company || "").split("(")[0].trim() : "";
      if (company && !srcN.includes(wNorm(company)) && !srcN.split(" ").includes(wNorm(company.split(" ")[0]))) add("error", "CV", company, "employer not in your profile or CV");
    }
    for (const g of FLOUS_RESUME.repeats(letter, cv).slice(0, 3)) add("warn", "Cover letter", g, "copied from the CV: the letter should add something new");
    if (name && cv && cv.name && wNorm(cv.name) !== wNorm(name)) add("error", "CV", cv.name, `name should be ${name}`);
    return issues;
  }
  const kitErrors = issues => issues.filter(i => i.level === "error").length;

  /* ---------- write a tailored kit (ATS CV, cover letter, answers) for a posting that has none ---------- */
  async function generateKit(D, listing, page) {
    const r = Object.assign({ title: page.title, company: page.host, description: page.text }, listing || {});
    const desc = (r.description || page.text || "").slice(0, 9000);
    const kind = r.kind || (/intern|stage|tirocinio/i.test(page.title) ? "internship" : "job");
    const Wr = D.writing || {}, master = masterFor(r), M = (Wr.masters || {})[master];
    const rule = studentRule(D, listing, page), studentOk = rule !== D.student_no;
    const strategy = Wr.strategies ? "LETTER STRATEGY: " + Wr.strategies[strategyFor(r, master)] : ((D.kind_notes || {})[kind]) || "";
    const prompt = (D.prompt || "").replace("{student_rule}", rule).replace("{kind_note}", strategy)
      .replace("{cv_version}", M ? M.text : "").replace("{writing_steps}", Wr.steps || "")
      .replace("{profile}", D.profile || "").replace("{cv}", (D.cv || "").slice(0, 12000))
      .replace("{kind}", kind).replace("{category}", r.category || "").replace("{title}", r.title || page.title)
      .replaceAll("{company}", r.company || page.host).replace("{location}", r.location || "n/a").replace("{mode}", r.mode || "")
      .replace("{desc}", desc).replace("{matched}", (r.matched || []).join(", ") || "none").replace("{missing}", (r.missing || []).join(", ") || "none");
    if (!prompt.trim()) return null;
    const facts = `${D.profile || ""}\n\nHER CV:\n${(D.cv || "").slice(0, 12000)}`, badness = g => kitErrors(g[1]) + (g[2] || []).filter(FLOUS_RESUME.removable).length;
    const write = async extra => {
      const kit = await ask(D.gemini_key, prompt + extra);
      if (!kit || !kit.ats_cv) return null;
      if (!studentOk && Array.isArray(kit.ats_cv.education))   // jobs: never show studies in progress
        kit.ats_cv.education = kit.ats_cv.education.filter(e => !/polytech|engineering degree|in progress|ongoing|expected/i.test(JSON.stringify(e)));
      kit.ats_cv = FLOUS_RESUME.lockCv(kit.ats_cv, D.base_cvs, studentOk);   // real employers, titles and dates only
      return [kit, kitCheck(D, r, kit, studentOk), await FLOUS_RESUME.factCheck(kit, Wr.fact_prompt, facts, `${r.title} at ${r.company || "n/a"}`, t => ask(D.gemini_key, t))];
    };
    let got = await write("");
    if (got && (got[1].length || (got[2] || []).length)) {   // the claim check found something: one retry with the exact list, keep the better one
      const fix = "\n\nYOUR PREVIOUS ANSWER FAILED THE CLAIM CHECK. Return the full JSON again with these fixed (say only what the profile or CV says in its place, never replace it with something else invented, and keep the letter's full length by telling more of the true stories):\n"
        + [...got[1], ...(got[2] || [])].slice(0, 20).map(i => `- ${i.where}: "${i.what}" (${i.why})`).join("\n");
      const again = await write(fix).catch(() => null);
      if (again && (again[2] || !got[2]) && badness(again) <= badness(got)) got = again;
    }
    if (!got) return null;
    const bad = got[2];
    got[0] = FLOUS_RESUME.strike(got[0], bad, D.base_cvs, studentOk, master);   // whatever is still unsupported is taken out
    got[1] = kitCheck(D, r, got[0], studentOk);
    if (kitErrors(got[1])) return null;   // never attach a CV that invents things: use the master CV instead
    return Object.assign(got[0], { checks: got[1], master, student_ok: studentOk, fact_checked: !!bad, struck: (bad || []).filter(FLOUS_RESUME.removable), doubts: (bad || []).filter(b => !FLOUS_RESUME.removable(b)), ready: true, profile_v: (D.living_profile || {}).version || "" });
  }

  return { DASHBOARD, loadDashboard, fetchBlob, deriveKey, decryptBlob, matchListing, buildPrompt, ask, cvFor, cvPdf, letterPdf,
           masterFor, strategyFor, kitCheck, kitFresh, studentRule, generateKit };
})();
