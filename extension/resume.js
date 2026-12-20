/* Flous résumé engine: turns a CV object (the apply kit's "ats_cv" shape, or a master CV from cv/profile.yaml) into a
   one-page, LaTeX-style PDF, and a cover letter in the same style. No libraries, no network.

   Look: the classic LaTeX résumé. Centred name in small caps, contact line with clickable links, small-caps section
   titles over a thin rule, bold role with the dates set flush right, italic company and place underneath, tight
   justified bullets. Set in Times (built into every PDF reader) with the exact Adobe letter widths below, so the
   right-aligned dates and justified lines come out exact. Shrinks the type step by step until it fits one page.

   ATS: real text in one column, standard section names (Summary, Experience, Skills, Education...), document title
   and author set, so applicant-tracking systems read every word.

   Shared by the extension (importScripts) and the dashboard (inlined at build time by agent/dashboard.py). */
var FLOUS_RESUME = (() => {
  /* Times widths (1/1000 em) for WinAnsi codes 32-255, from the Adobe AFM files (Times-Roman, Bold, Italic, BoldItalic) */
  const W = {
    R: [250,333,408,500,500,833,778,180,333,333,500,564,250,333,250,278,500,500,500,500,500,500,500,500,500,500,278,278,564,564,564,444,921,722,667,667,722,611,556,722,722,333,389,722,611,889,722,722,556,722,667,556,611,722,722,944,722,722,611,333,278,333,469,500,333,444,500,444,500,444,333,500,500,278,278,500,278,778,500,500,500,500,333,389,278,500,500,722,500,500,444,480,200,480,541,0,0,0,333,500,444,1000,500,500,333,1000,556,333,889,0,611,0,0,333,333,444,444,350,500,1000,333,980,389,333,722,0,444,722,250,333,500,500,500,500,200,500,333,760,276,500,564,333,760,333,400,564,0,0,333,500,453,250,333,0,310,500,750,750,750,444,722,722,722,722,722,722,889,667,611,611,611,611,333,333,333,333,722,722,722,722,722,722,722,564,722,722,722,722,722,722,556,500,444,444,444,444,444,444,667,444,444,444,444,444,278,278,278,278,500,500,500,500,500,500,500,564,500,500,500,500,500,500,500,500],
    B: [250,333,555,500,500,1000,833,278,333,333,500,570,250,333,250,278,500,500,500,500,500,500,500,500,500,500,333,333,570,570,570,500,930,722,667,722,722,667,611,778,778,389,500,778,667,944,722,778,611,778,722,556,667,722,722,1000,722,722,667,333,278,333,581,500,333,500,556,444,556,444,333,500,556,278,333,556,278,833,556,500,556,556,444,389,333,556,500,722,500,500,444,394,220,394,520,0,0,0,333,500,500,1000,500,500,333,1000,556,333,1000,0,667,0,0,333,333,500,500,350,500,1000,333,1000,389,333,722,0,444,722,250,333,500,500,500,500,220,500,333,747,300,500,570,333,747,333,400,570,0,0,333,556,540,250,333,0,330,500,750,750,750,500,722,722,722,722,722,722,1000,722,667,667,667,667,389,389,389,389,722,722,778,778,778,778,778,570,778,722,722,722,722,722,611,556,500,500,500,500,500,500,722,444,444,444,444,444,278,278,278,278,500,556,500,500,500,500,500,570,500,556,556,556,556,500,556,500],
    I: [250,333,420,500,500,833,778,214,333,333,500,675,250,333,250,278,500,500,500,500,500,500,500,500,500,500,333,333,675,675,675,500,920,611,611,667,722,611,611,722,722,333,444,667,556,833,667,722,611,722,611,500,556,722,611,833,611,556,556,389,278,389,422,500,333,500,500,444,500,444,278,500,500,278,278,444,278,722,500,500,500,500,389,389,278,500,444,667,444,444,389,400,275,400,541,0,0,0,333,500,556,889,500,500,333,1000,500,333,944,0,556,0,0,333,333,556,556,350,500,889,333,980,389,333,667,0,389,556,250,389,500,500,500,500,275,500,333,760,276,500,675,333,760,333,400,675,0,0,333,500,523,250,333,0,310,500,750,750,750,500,611,611,611,611,611,611,889,667,611,611,611,611,333,333,333,333,722,667,722,722,722,722,722,675,722,722,722,722,722,556,611,500,500,500,500,500,500,500,667,444,444,444,444,444,278,278,278,278,500,500,500,500,500,500,500,675,500,500,500,500,500,444,500,444],
    BI: [250,389,555,500,500,833,778,278,333,333,500,570,250,333,250,278,500,500,500,500,500,500,500,500,500,500,333,333,570,570,570,500,832,667,667,667,722,667,667,722,778,389,500,667,611,889,722,722,611,722,667,556,611,722,667,889,667,611,611,333,278,333,570,500,333,500,500,444,500,444,333,500,556,278,278,500,278,778,556,500,500,500,389,389,278,556,444,667,500,444,389,348,220,348,570,0,0,0,333,500,500,1000,500,500,333,1000,556,333,944,0,611,0,0,333,333,500,500,350,500,1000,333,1000,389,333,722,0,389,611,250,389,500,500,500,500,220,500,333,747,266,500,606,333,747,333,400,570,0,0,333,576,500,250,333,0,300,500,750,750,750,500,667,667,667,667,667,667,944,667,667,667,667,667,389,389,389,389,722,722,722,722,722,722,722,570,722,722,722,722,722,611,611,500,500,500,500,500,500,500,722,444,444,444,444,444,278,278,278,278,500,556,500,500,500,500,500,570,500,556,556,556,556,444,500,444],
  };
  const FONTS = { R: "Times-Roman", B: "Times-Bold", I: "Times-Italic", BI: "Times-BoldItalic" };
  const CP = { "‚": 130, "ƒ": 131, "„": 132, "…": 133, "†": 134, "‡": 135, "ˆ": 136, "‰": 137, "Š": 138, "‹": 139, "Œ": 140,
               "Ž": 142, "‘": 145, "’": 146, "“": 147, "”": 148, "•": 149, "–": 150, "—": 151, "˜": 152, "™": 153, "š": 154,
               "›": 155, "œ": 156, "ž": 158, "Ÿ": 159 };
  const SWAP = { "€": "EUR", "→": "->", "←": "<-", "≥": ">=", "≤": "<=", "✓": "", "✔": "", "★": "*", "●": "•", "▪": "•",
                 "◦": "•", "‣": "•", "\uF0B7": "•", "\u2011": "-", "\u2212": "-", "\u00A0": " ", "\u202F": " ", "\u2009": " ",
                 "\u200B": "", "\uFEFF": "", "²": "2", "³": "3", "¹": "1", "\t": " " };
  /* text -> WinAnsi byte codes (accents kept; anything else falls back to its base letter, then "?") */
  function codes(s) {
    const out = [];
    for (const ch of String(s == null ? "" : s).normalize("NFC")) {
      if (SWAP[ch] !== undefined) { for (const c of SWAP[ch]) out.push(CP[c] || c.charCodeAt(0)); continue; }
      const u = ch.codePointAt(0);
      if (CP[ch]) out.push(CP[ch]);
      else if ((u >= 32 && u < 127) || (u >= 160 && u < 256)) out.push(u);
      else if (u < 32) out.push(32);
      else { const b = ch.normalize("NFD").replace(/[\u0300-\u036F]/g, ""); out.push(b.length === 1 && b.charCodeAt(0) < 256 ? b.charCodeAt(0) : 63); }
    }
    return out;
  }
  const width = (cs, f, size) => { let w = 0; for (const c of cs) w += W[f][c - 32] || 0; return w * size / 1000; };
  function str(cs) {
    let s = "";
    for (const c of cs) s += c === 40 || c === 41 || c === 92 ? "\\" + String.fromCharCode(c) : c < 128 ? String.fromCharCode(c) : "\\" + c.toString(8).padStart(3, "0");
    return "(" + s + ")";
  }
  const n = v => (Math.round(v * 100) / 100).toString();
  const list = v => Array.isArray(v) ? v.map(x => x && typeof x === "object" ? Object.values(x).filter(Boolean).join(", ") : String(x)).filter(s => s.trim())
    : v ? String(v).split(/\n+/).map(s => s.replace(/^[\s•\-*]+/, "")).filter(Boolean) : [];
  /* small caps the LaTeX way: capitals at full size, lower-case letters as smaller capitals */
  function smallCaps(text, f, size) {
    const out = [];
    for (const part of String(text).split(/(\p{Ll}+)/u)) if (part) out.push({ t: part.toUpperCase(), f, size: /\p{Ll}/u.test(part) ? size * 0.8 : size });
    return out;
  }

  /* ---------- page layout ---------- */
  function Page(opt) {
    const P = { w: 595.28, h: 841.89, m: opt.margin, top: opt.top, bottom: opt.bottom || opt.top };
    const pages = [{ ops: [], links: [] }];
    const S = { P, pages, y: P.h - P.top, left: P.m, right: P.w - P.m, get cur() { return pages[pages.length - 1]; } };
    S.need = h => { if (S.y - h < P.bottom) { pages.push({ ops: [], links: [] }); S.y = P.h - P.top; } };
    /* split runs [{t, f, size}] into words: [{segs: [{f, size, cs}], w, sw}] */
    S.words = runs => {
      const out = []; let cur = null;
      for (const r of runs) for (const p of String(r.t == null ? "" : r.t).split(/(\s+)/)) {
        if (!p) continue;
        if (/^\s+$/.test(p)) { cur = null; continue; }
        const seg = { f: r.f, size: r.size, cs: codes(p) };
        if (!seg.cs.length) continue;
        if (!cur) { cur = { segs: [], w: 0, sw: width([32], r.f, r.size) }; out.push(cur); }
        cur.segs.push(seg); cur.w += width(seg.cs, seg.f, seg.size);
      }
      return out;
    };
    S.breakLines = (words, max) => {
      const lines = []; let line = [], w = 0;
      for (const wd of words) {
        const add = line.length ? wd.sw + wd.w : wd.w;
        if (line.length && w + add > max) { lines.push({ words: line, w }); line = [wd]; w = wd.w; }
        else { line.push(wd); w += add; }
      }
      if (line.length) lines.push({ words: line, w });
      return lines;
    };
    S.drawLine = (x, y, line, tw) => {
      const ops = [`BT ${n(x)} ${n(y)} Td ${n(tw || 0)} Tw`];
      let font = "";
      line.words.forEach((wd, i) => wd.segs.forEach((sg, j) => {
        const k = `${sg.f} ${sg.size}`;
        if (k !== font) { ops.push(`/${sg.f} ${n(sg.size)} Tf`); font = k; }
        ops.push(str(i && !j ? [32, ...sg.cs] : sg.cs) + " Tj");
      }));
      ops.push("ET");
      S.cur.ops.push(ops.join(" "));
    };
    /* a paragraph: wrapped in [x, x + max], optionally justified (never the last line) */
    S.para = (runs, o = {}) => {
      const x = o.x != null ? o.x : S.left, max = o.max != null ? o.max : S.right - x, lead = o.lead;
      const lines = S.breakLines(S.words(runs), max);
      lines.forEach((ln, i) => {
        S.need(lead); S.y -= lead;
        const gaps = ln.words.length - 1, extra = (max - ln.w) / Math.max(gaps, 1);
        const just = o.justify && i < lines.length - 1 && gaps > 0 && extra < lead * 0.55;
        if (o.bullet && i === 0) S.drawLine(o.bullet.x, S.y, { words: S.words([o.bullet.run]) }, 0);
        const lx = o.center ? x + (max - ln.w) / 2 : x;
        S.drawLine(lx, S.y, ln, just ? extra : 0);
      });
      return lines.length;
    };
    /* one row with text on the left and text flush right (dates, places) */
    S.row = (leftRuns, rightRuns, lead) => {
      const rw = S.words(rightRuns), rWidth = rw.reduce((a, w, i) => a + w.w + (i ? w.sw : 0), 0);
      const lines = S.breakLines(S.words(leftRuns), S.right - S.left - (rWidth ? rWidth + 12 : 0));
      lines.forEach((ln, i) => {
        S.need(lead); S.y -= lead;
        S.drawLine(S.left, S.y, ln, 0);
        if (!i && rw.length) S.drawLine(S.right - rWidth, S.y, { words: rw }, 0);
      });
    };
    S.rule = (y, w = 0.5) => S.cur.ops.push(`${n(w)} w ${n(S.left)} ${n(y)} m ${n(S.right)} ${n(y)} l S`);
    S.link = (x, y, w, h, url) => S.cur.links.push([x, y, w, h, url]);
    return S;
  }

  /* contact items: [{text, url}] from the applicant record (preferred) or the CV's "contact" line */
  function contactItems(cv, A) {
    A = A || {};
    const raw = [A.email, A.phone, A.location || [A.city, A.country].filter(Boolean).join(", "), A.portfolio, A.linkedin, A.github].filter(Boolean);
    const items = raw.length ? raw : String((cv && cv.contact) || "").split(/\s*[|·•]\s*/).filter(Boolean);
    return items.map(t => {
      t = String(t).trim();
      if (/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(t)) return { text: t, url: "mailto:" + t };
      if (/^https?:\/\/\S+$/i.test(t) || /^(www\.)?(linkedin\.com|github\.com|gitlab\.com)\/\S+$/i.test(t))
        return { text: t.replace(/^https?:\/\/(www\.)?/i, "").replace(/\/$/, ""), url: /^https?:/i.test(t) ? t : "https://" + t };
      return { text: t };
    });
  }

  function header(S, s, name, headline, items) {
    const nameRuns = smallCaps(name || "", "R", s * 2.45);
    S.para(nameRuns, { center: true, lead: s * 2.2 });
    if (headline) { S.y -= s * 0.5;   /* a clear gap: ATS readers keep the name and the headline on separate lines */ S.para([{ t: headline, f: "I", size: s * 1.02 }], { center: true, lead: s * 1.3 }); }
    /* contact line: items separated by thin bars, links underlined and clickable */
    const cs = s * 0.92, sep = "  |  ", sepW = width(codes(sep), "R", cs);
    const parts = items.map(it => ({ ...it, cs: codes(it.text), w: width(codes(it.text), "R", cs) }));
    const rows = []; let row = [], rw = 0;
    for (const p of parts) { const add = (row.length ? sepW : 0) + p.w; if (row.length && rw + add > S.right - S.left) { rows.push([row, rw]); row = [p]; rw = p.w; } else { row.push(p); rw += add; } }
    if (row.length) rows.push([row, rw]);
    if (rows.length === 2) {   // two lines: balance them (3 + 3) instead of leaving one item alone
      const k = Math.ceil(parts.length / 2), wOf = r => r.reduce((a, p, i) => a + p.w + (i ? sepW : 0), 0);
      const a = parts.slice(0, k), b = parts.slice(k);
      if (wOf(a) <= S.right - S.left && wOf(b) <= S.right - S.left) rows.splice(0, 2, [a, wOf(a)], [b, wOf(b)]);
    }
    S.y -= s * 0.25;
    for (const [r, w] of rows) {
      S.need(s * 1.3); S.y -= s * 1.3;
      let x = S.left + (S.right - S.left - w) / 2;
      r.forEach((p, i) => {
        if (i) { S.drawLine(x, S.y, { words: [{ segs: [{ f: "R", size: cs, cs: codes(sep) }], w: sepW }] }, 0); x += sepW; }
        S.drawLine(x, S.y, { words: [{ segs: [{ f: "R", size: cs, cs: p.cs }], w: p.w }] }, 0);
        if (p.url) { S.cur.ops.push(`0.4 w ${n(x)} ${n(S.y - 1.6)} m ${n(x + p.w)} ${n(S.y - 1.6)} l S`); S.link(x, S.y - 2.5, p.w, cs + 2, p.url); }
        x += p.w;
      });
    }
  }
  function heading(S, s, title) {
    S.y -= s * 0.62;
    S.need(s * 3.6);  // keep a title with the first lines under it
    S.para(smallCaps(title, "R", s * 1.22), { lead: s * 1.25 });
    S.rule(S.y - s * 0.32, 0.5);
    S.y -= s * 0.38;
  }
  function bullets(S, s, items) {
    const bs = s * 0.97;
    for (const b of list(items)) S.para([{ t: b, f: "R", size: bs }], { x: S.left + 15, justify: true, lead: bs * 1.2, bullet: { x: S.left + 5, run: { t: "•", f: "R", size: bs } } });
  }

  const SECTIONS = {
    summary(S, s, cv) {
      if (!cv.summary) return;
      heading(S, s, "Summary");
      S.para([{ t: String(cv.summary).replace(/\s+/g, " ").trim(), f: "R", size: s }], { justify: true, lead: s * 1.22 });
    },
    experience(S, s, cv) {
      const ex = (cv.experience || []).filter(Boolean);
      if (!ex.length) return;
      heading(S, s, "Experience");
      ex.forEach((e, i) => {
        if (typeof e !== "object") { S.para([{ t: String(e), f: "R", size: s }], { lead: s * 1.22 }); return; }
        const prev = ex[i - 1];
        if (i && e.company && prev && typeof prev === "object" && prev.company === e.company) {   // another role, same company
          S.y -= s * 0.12; S.need(s * 2.6);
          S.row([{ t: e.title || "", f: "I", size: s * 0.97 }], [{ t: e.dates || "", f: "R", size: s }], s * 1.2);
          return bullets(S, s, e.bullets);
        }
        if (i) S.y -= s * 0.42;
        S.need(s * 3.8);
        S.row([{ t: e.company || e.title || "", f: "B", size: s * 1.02 }], [{ t: e.dates || "", f: "R", size: s }], s * 1.25);
        if (e.company && e.title || e.location) S.row([{ t: e.company ? e.title || "" : "", f: "I", size: s * 0.97 }], [{ t: e.location || "", f: "I", size: s * 0.97 }], s * 1.18);
        bullets(S, s, e.bullets);
      });
    },
    projects(S, s, cv) {
      const pr = (cv.projects || []).filter(Boolean);
      if (!pr.length) return;
      heading(S, s, "Projects");
      pr.forEach((p, i) => {
        if (typeof p !== "object") { S.para([{ t: String(p), f: "R", size: s }], { lead: s * 1.22 }); return; }
        if (i) S.y -= s * 0.42;
        S.need(s * 3.4);
        const left = [{ t: p.name || "", f: "B", size: s * 1.02 }];
        if (p.tech) left.push({ t: " | ", f: "R", size: s }, { t: Array.isArray(p.tech) ? p.tech.join(", ") : p.tech, f: "I", size: s * 0.97 });
        S.row(left, [{ t: p.dates || "", f: "R", size: s }], s * 1.25);
        if (p.role) S.row([{ t: p.role, f: "I", size: s * 0.97 }], [], s * 1.18);
        bullets(S, s, p.bullets);
      });
    },
    skills(S, s, cv) {
      const sk = list(cv.skills);
      if (!sk.length) return;
      heading(S, s, "Skills");
      for (const line of sk) {
        const m = line.match(/^([^:]{2,40}):\s*(.+)$/);
        S.para(m ? [{ t: m[1] + ":", f: "B", size: s }, { t: " " + m[2], f: "R", size: s }] : [{ t: line, f: "R", size: s }], { lead: s * 1.24 });
      }
    },
    education(S, s, cv) {
      const ed = (cv.education || []).filter(Boolean);
      if (!ed.length) return;
      heading(S, s, "Education");
      ed.forEach((e, i) => {
        if (typeof e !== "object") { S.para([{ t: String(e), f: "R", size: s }], { lead: s * 1.22 }); return; }
        if (i) S.y -= s * 0.3;
        S.need(s * 2.6);
        S.row([{ t: e.school || e.degree || "", f: "B", size: s * 1.02 }], [{ t: e.dates || "", f: "R", size: s }], s * 1.25);
        if (e.school && e.degree || e.location) S.row([{ t: e.school ? e.degree || "" : "", f: "I", size: s * 0.97 }], [{ t: e.location || "", f: "I", size: s * 0.97 }], s * 1.18);
        bullets(S, s, e.bullets || e.details);
      });
    },
    certifications(S, s, cv) {
      const c = list(cv.certifications);
      if (!c.length) return;
      heading(S, s, "Certifications");
      const cs = s * 0.97, lead = cs * 1.22;
      if (c.length < 4) return bullets(S, s, c);
      const half = (S.right - S.left) / 2, rows = Math.ceil(c.length / 2);
      for (let r = 0; r < rows; r++) {   // two columns, read left to right
        const y0 = S.y; let low = y0;
        [c[r * 2], c[r * 2 + 1]].forEach((t, k) => {
          if (!t) return;
          S.y = y0;
          S.para([{ t, f: "R", size: cs }], { x: S.left + 15 + k * half, max: half - 22, lead, bullet: { x: S.left + 5 + k * half, run: { t: "•", f: "R", size: cs } } });
          low = Math.min(low, S.y);
        });
        S.y = low;
      }
    },
    languages(S, s, cv) {
      const l = list(cv.languages).flatMap(x => x.split(/\s*,\s*(?![^()]*\))/));
      if (!l.length) return;
      heading(S, s, "Languages");
      S.para([{ t: l.join("  ·  "), f: "R", size: s }], { lead: s * 1.24 });
    },
  };
  const DEFAULT_ORDER = ["summary", "experience", "projects", "skills", "education", "certifications", "languages"];

  function render(cv, A, s) {
    const S = Page({ margin: 40 + (s - 9) * 4, top: 30 + (s - 9) * 4 });
    const name = cv.name || [A && A.first_name, A && A.last_name].filter(Boolean).join(" ");
    header(S, s, name, cv.headline, contactItems(cv, A));
    const order = Array.isArray(cv.order) && cv.order.length ? cv.order : DEFAULT_ORDER;
    for (const k of order) if (SECTIONS[k]) SECTIONS[k](S, s, cv);
    return S;
  }
  /* the CV: the largest type size (11 pt down to 9.2 pt) that fits on one page */
  function cvLayout(cv, A) {
    cv = cv || {};
    let S;
    for (const s of [11, 10.6, 10.3, 10, 9.75, 9.5, 9.2]) { S = render(cv, A, s); if (S.pages.length === 1) return { S, size: s }; }
    return { S: render(cv, A, 10), size: 10 };
  }
  function letterLayout(text, A, opts) {
    A = A || {};
    let S;
    for (const s of [11.5, 11, 10.5, 10]) {
      S = Page({ margin: 58, top: 52 });
      header(S, s * 0.84, [A.first_name, A.last_name].filter(Boolean).join(" "), opts && opts.headline, contactItems(null, A));
      S.rule(S.y - s * 0.6, 0.5); S.y -= s * 2.2;
      const date = (opts && opts.date) || new Date().toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
      S.para([{ t: date, f: "R", size: s }], { lead: s * 1.3 }); S.y -= s * 1.1;
      for (const p of String(text || "").replace(/\r/g, "").split(/\n/)) {
        if (!p.trim()) { S.y -= s * 0.35; continue; }
        S.para([{ t: p.trim(), f: "R", size: s }], { justify: true, lead: s * 1.32 });
        S.y -= s * 0.4;
      }
      if (S.pages.length === 1) break;
    }
    return { S };
  }

  /* ---------- the PDF file ---------- */
  function pdf(S, info) {
    const objs = [], add = o => { objs.push(o); return objs.length; };
    const catalog = add(""), pagesObj = add("");
    const fontRefs = Object.entries(FONTS).map(([k, name]) => `/${k} ${add(`<< /Type /Font /Subtype /Type1 /BaseFont /${name} /Encoding /WinAnsiEncoding >>`)} 0 R`).join(" ");
    const kids = [];
    for (const p of S.pages) {
      const content = "0 g 0 G\n" + p.ops.join("\n");
      const cs = add(`<< /Length ${content.length} >>\nstream\n${content}\nendstream`);
      const annots = p.links.map(([x, y, w, h, url]) => add(`<< /Type /Annot /Subtype /Link /Rect [${n(x)} ${n(y)} ${n(x + w)} ${n(y + h)}] /Border [0 0 0] /A << /S /URI /URI ${str(codes(url))} >> >>`));
      kids.push(add(`<< /Type /Page /Parent ${pagesObj} 0 R /MediaBox [0 0 ${S.P.w} ${S.P.h}] /Resources << /Font << ${fontRefs} >> >> /Contents ${cs} 0 R${annots.length ? ` /Annots [${annots.map(a => a + " 0 R").join(" ")}]` : ""} >>`));
    }
    objs[catalog - 1] = `<< /Type /Catalog /Pages ${pagesObj} 0 R >>`;
    objs[pagesObj - 1] = `<< /Type /Pages /Kids [${kids.map(k => k + " 0 R").join(" ")}] /Count ${kids.length} >>`;
    const meta = add(`<< /Title ${str(codes(info.title || ""))} /Author ${str(codes(info.author || ""))} /Subject ${str(codes(info.subject || ""))} /Creator (Flous) /Producer (Flous) >>`);
    let out = "%PDF-1.4\n%\xE2\xE3\xCF\xD3\n"; const offsets = [];
    objs.forEach((o, i) => { offsets.push(out.length); out += `${i + 1} 0 obj\n${o}\nendobj\n`; });
    const xref = out.length;
    out += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n` + offsets.map(o => String(o).padStart(10, "0") + " 00000 n \n").join("");
    out += `trailer\n<< /Size ${objs.length + 1} /Root ${catalog} 0 R /Info ${meta} 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
    return btoa(out);   // every character is below 256, so this is the exact bytes
  }
  const fullName = (cv, A) => (cv && cv.name) || [A && A.first_name, A && A.last_name].filter(Boolean).join(" ");

  /* base64 PDF of a CV; info: {pages, size} for checks */
  function cvPdf(cv, A) {
    const { S, size } = cvLayout(cv, A);
    const name = fullName(cv, A);
    const b64 = pdf(S, { title: `${name} - CV`, author: name, subject: (cv && cv.headline) || "Curriculum vitae" });
    return { b64, pages: S.pages.length, size };
  }
  function letterPdf(text, A, opts) {
    const { S } = letterLayout(text, A, opts);
    const name = fullName(null, A);
    return { b64: pdf(S, { title: `${name} - Cover letter`, author: name, subject: "Cover letter" }), pages: S.pages.length };
  }
  const toBytes = b64 => { const bin = atob(b64), u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i); return u; };

  /* ---------- locked history (same rules as lock() and repeats() in agent/resume.py) ---------- */
  const words = s => String(s || "").toLowerCase().match(/[a-z0-9]+/g) || [];
  const GENERIC = new Set("the and for through via of in ai intern internship research fellowship winter web development robotics airports europe eu mea market inc ltd".split(" "));
  const key = s => new Set(words(s).filter(w => !GENERIC.has(w)));
  const meet = (a, b) => [...a].some(x => b.has(x));
  const MON = "jan feb mar apr may jun jul aug sep oct nov dec".split(" ");
  function when(p) {
    p = p.trim();
    const m = p.match(/^([A-Za-z]{3})[a-z]*\.?\s+(\d{4})$/), i = m ? MON.indexOf(m[1].toLowerCase()) : -1;
    return i >= 0 ? `${m[2]}-${String(i + 1).padStart(2, "0")}` : /^\d{4}$/.test(p) ? p : "";
  }
  function span(d) {
    const [a, b = ""] = String(d || "").trim().split(/\s*[–—]\s*|\s+-\s+/), cur = /^(present|now|ongoing)/i.test(b.trim());
    return `${when(a)}|${cur ? "now" : when(b)}`;
  }
  function rolesOf(entry, real) {
    const mine = key(entry.company), same = real.map((_, i) => i).filter(i => meet(mine, key(real[i].company)));
    if (same.length < 2) return same;
    const exact = same.filter(i => span(entry.dates) === span(real[i].dates)), title = key(entry.title);
    const named = same.filter(i => {
      const others = new Set(same.filter(j => j !== i).flatMap(j => words(real[j].title)));
      return [...key(real[i].title)].some(w => !others.has(w) && title.has(w));
    });
    if (named.length > 1 || (exact.length === 1 && named.length && named[0] !== exact[0])) return same;
    return exact.length === 1 ? exact : same;
  }
  function lockCv(cv, bases, studentOk) {
    const all = Object.values(bases || {}), real = [];
    for (const b of all) for (const e of b.experience || []) if (!real.some(x => x.title === e.title && x.company === e.company)) real.push(e);
    if (!cv || typeof cv !== "object" || !real.length) return cv;
    let order = []; const bullets = {};
    for (const e of Array.isArray(cv.experience) ? cv.experience : []) {
      if (!e || typeof e !== "object") continue;
      const got = rolesOf(e, real);
      for (const i of got) if (!order.includes(i)) { order.push(i); bullets[i] = []; }
      if (got.length === 1) bullets[got[0]].push(...[].concat(e.bullets || []).map(String).filter(b => b.trim()));
    }
    if (!order.length) order = real.map((_, i) => i);
    const recent = [...new Set(real.map(e => e.company))].slice(0, 2);   // the two latest employers are never left out: no gaps
    real.forEach((e, i) => { if (recent.includes(e.company) && !order.includes(i)) order.push(i); });
    const final = [];
    for (const i of order) if (!final.includes(i)) real.forEach((r, j) => { if (r.company === real[i].company) final.push(j); });
    const edu = ((studentOk ? bases.research : bases.ai) || all[0]).education || [];
    return Object.assign({}, cv, {
      experience: final.map(i => Object.assign({}, real[i], { bullets: (bullets[i] || []).length ? bullets[i] : [...(real[i].bullets || [])] })),
      education: edu.length ? edu.map(e => Object.assign({}, e)) : cv.education || [] });
  }
  function repeats(letter, cv, n = 8) {
    const w = words(letter), grams = new Set(), out = [];
    for (const k of ["experience", "projects"]) for (const e of (cv && Array.isArray(cv[k]) ? cv[k] : [])) for (const b of [].concat((e && e.bullets) || [])) {
      const x = words(b);
      for (let i = 0; i + n <= x.length; i++) grams.add(x.slice(i, i + n).join(" "));
    }
    for (let i = 0; i + n <= w.length;) { const g = w.slice(i, i + n).join(" "); if (grams.has(g)) { out.push(g); i += n; } else i++; }
    return out;
  }

  /* ---------- fact check (same rules as claims(), fact_check() and strike() in agent/writing.py) ---------- */
  const sentences = t => String(t || "").split("\n").flatMap(x => x.split(/(?<=[.!?])\s+/)).map(x => x.trim()).filter(x => x.split(/\s+/).length > 3);
  const arr = v => Array.isArray(v) ? v : [];
  const objs = v => arr(v).filter(x => x && typeof x === "object");
  function claims(ai) {
    const cv = (ai && ai.ats_cv) || {}, out = sentences(cv.summary).map(what => ({ where: "CV summary", what }));
    for (const k of ["experience", "projects"]) for (const e of objs(cv[k])) for (const b of arr(e.bullets)) out.push({ where: `CV · ${e.company || e.name || ""}`, what: String(b) });
    sentences(ai.cover_letter).forEach(what => out.push({ where: "Cover letter", what }));
    arr(ai.screening_answers).forEach((a, i) => { if (a && typeof a === "object") sentences(a.answer).forEach(what => out.push({ where: `Answer ${i + 1}`, what })); });
    return out;
  }
  /* askJson(prompt) -> object. Returns the unsupported sentences, or null when the check could not run */
  async function factCheck(ai, promptText, facts, job, askJson) {
    const items = claims(ai); if (!promptText) return null; if (!items.length) return [];
    const fill = { facts, job, items: items.map((c, i) => `${i + 1}. [${c.where}] ${c.what}`).join("\n") };
    try {
      const got = await askJson(promptText.replace(/\{(facts|job|items)\}/g, (_, k) => fill[k]));
      if (!got || !Array.isArray(got.bad)) return null;
      return got.bad.filter(b => b && items[+b.id - 1]).map(b => ({ ...items[+b.id - 1], why: String(b.why || "").slice(0, 160), level: b.level === "stretch" ? "stretch" : "invented" }));
    } catch (e) { return null; }
  }
  const removable = b => b.level !== "stretch" || b.where.startsWith("CV");   // stretched wording in a letter is kept and shown
  function strike(ai, bad, bases, studentOk, master) {
    const gone = new Set((bad || []).filter(removable).map(b => b.what));
    if (!gone.size) return ai;
    const clean = t => { t = String(t || ""); for (const g of gone) t = t.split(g).join(""); return t.split("\n").map(x => x.trim().split(/\s+/).join(" ")).join("\n").replace(/\n{3,}/g, "\n\n").trim(); };
    const out = Object.assign({}, ai, { cover_letter: clean(ai.cover_letter),
      screening_answers: objs(ai.screening_answers).map(a => Object.assign({}, a, { answer: clean(a.answer) })).filter(a => a.answer) });
    if (ai.ats_cv && typeof ai.ats_cv === "object") {
      const cv = Object.assign({}, ai.ats_cv, { summary: clean(ai.ats_cv.summary) });
      if (words(cv.summary).length < 15) cv.summary = String((bases[master] || {}).summary || cv.summary);
      for (const k of ["experience", "projects"]) cv[k] = objs(cv[k]).map(e => Object.assign({}, e, { bullets: arr(e.bullets).filter(b => !gone.has(String(b))) }));
      cv.projects = cv.projects.filter(e => e.bullets.length);
      out.ats_cv = lockCv(cv, bases, studentOk);
    }
    return out;
  }

  return { cvPdf, letterPdf, toBytes, codes, width, lockCv, repeats, claims, factCheck, strike, removable };
})();
if (typeof module !== "undefined" && module.exports) module.exports = FLOUS_RESUME;
