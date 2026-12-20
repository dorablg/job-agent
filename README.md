# Flous — a free, automated career agent

Flous finds jobs, paid internships, contracts, alternance, study-and-work programmes and fellowships that
match **your CV**. It checks each one with AI, writes a tailored ATS CV, cover letter and answers, applies for you
where it's safe, reads the replies in your Gmail, and reminds you of every deadline. It runs **for free** on GitHub
(your computer can be off). Everything personal is **encrypted**.

```
 every ~3 h on GitHub Actions                                   you
 ┌───────────────────────────────────────────────────────┐   ┌─────────────────────────────────┐
 │ 13 sources ─► filters ─► CV match + ATS score         │   │ 🌐 encrypted website / phone app │
 │   ─► AI check (realistic chance, visa, fit)            │──►│ 💬 Telegram alerts + reminders   │
 │   ─► AI apply kit (ATS CV, letter, answers)            │   │ ⚡ browser extension = agents    │
 │ Gmail replies ─► statuses, tasks, morning reminders    │   │ 📗 Google Sheet of applications  │
 └───────────────────────────────────────────────────────┘   └─────────────────────────────────┘
```

## What it does

| | |
|---|---|
| 🔎 **Finds** | Postings from 13 sources: ~140 company career boards (Greenhouse, Lever, Ashby, SmartRecruiters, Recruitee, Workable), Workable's remote-from-Tunisia search, RemJobs (remote roles open to Tunisia), Working Nomads, Alignerr AI-training contracts, Remotive, RemoteOK, Jobicy, Himalayas, Arbeitnow, Jooble, opportunity sites and a hand-researched list of programmes. |
| 🎯 **Filters** | Remote work only, for foreign employers, that she can do while living in Tunisia (open worldwide, to a region that includes Tunisia, or naming Tunisia). No on-site, hybrid or relocation, no Tunisian employers or TND pay. Ten target families (fintech & risk ops, technical & product support, customer success, AI / LLM ops, data, junior software, QA, business ops, AI training contracts, paid research). No sales, cold calling, data entry, events or unpaid work; one listing per role per company. |
| 🤖 **Checks with AI** | Each posting gets skills, hiring-odds and career scores, location eligibility, currency, published pay and schedule, then a priority out of 100 (eligibility 25, EUR/USD pay 20, skills 20, hiring odds 10, career 10, schedule 10, freshness 5). Hard-rule breaks are dropped. |
| 🧭 **Verifies** | Every opportunity has a type (job, fellowship, scholarship, conference, mobility) and the same checks: open to Tunisia yes / no / unknown, backed by the exact sentence from the page (unknown is never treated as yes); funding item by item (tuition, travel, accommodation, stipend…), never just “fully funded”; pay-to-apply, expired and closed-to-Tunisia ones are rejected with the reason. |
| 🧬 **Living profile** | One private profile (`cv/profile.yaml`, encrypted in `cv.enc`) with verified facts and an achievement bank. Only confirmed items reach the AI; unconfirmed ones wait on the Profile page. Each apply kit records the profile version it was written from. |
| ✍️ **Writes honestly** | Each kit starts from one of 3 master CVs (AI & Engineering, Fintech & Operations, Research & AI Safety) with a letter strategy for its kind (job, fintech role, fellowship, master's, conference grant, programme), built on her 3 strongest true stories. A claim checker then compares every number, employer and name with the profile, CV and posting, and flags placeholders, studies on job applications, unconfirmed facts and generic phrases; the AI gets one retry with the exact list. The **Final check** in the apply kit re-runs on every edit. |
| 🧭 **Plans before writing** | For each job the AI first writes a plan (what they need, how to present her, the proof, what to leave out, the honest gaps), then the CV and letter follow it. Employers, titles, dates and education are copied from the profile by code, never by the AI. A second AI pass compares every sentence with the profile: inventions are rewritten once, then removed, and strongly worded ones are shown to her. Letters follow the optional `voice:` section of the profile (rules and samples she wrote). |
| 🧪 **What works** | Every application records its kind of job and the CV that was sent. Applications → Overview compares replies and interviews, with a likely range, and says "not enough data yet" below 10 applications. |
| 📄 **LaTeX-style CVs** | Every CV and cover letter is a one-page PDF in the classic LaTeX résumé layout (small-caps name and headings, dates flush right, justified bullets, clickable links), made in the browser by `extension/resume.js` and still fully readable by applicant-tracking systems. Built from the structured `resume:` section of the profile, never from text scraped out of an old PDF. The extension attaches the tailored CV, or the right master CV when a job has none yet. |
| 🧭 **Search** | Type anything on the dashboard's Search page ("paid AI conferences 2027", "AI master's scholarships for Tunisians", "work in Bali"). A GitHub job plans the search with the free AI, searches trusted opportunity sites and job boards (and the whole web with a free `TAVILY_API_KEY`), opens the official pages, and keeps only quotes that are really on the page. Results come back grouped as verified / needs checking / rejected, ready to track or prepare. The request is encrypted in the browser, so nothing readable appears on the public repo. One-tap start with an optional `SEARCH_TOKEN` (fine-grained, Actions read/write on this repo only). |
| 📌 **Watches** | Five standing searches in `config.yaml` run by themselves every day (2 per day, each on its own schedule): AI & research fellowships, funded tech programmes, master's scholarships, funded conferences & summer schools, and legal ways to work abroad. Each keeps one list on the Search page (still-open results only), and new verified ones come to Telegram. Non-job results are ranked out of 100: fit 35, what is really paid 25, Tunisia eligibility 15, career value 15, urgency 10, minus effort. |
| ✍️ **Writes** | A full ATS CV in one of two versions (Fintech & Technical Operations, or AI & Data, picked from the category), a cover letter, screening answers and tips. |
| 💬 **Alerts** | Telegram cards with the match, chance, missing keywords, tips and the CV/letter files. |
| 🌐 **Website & phone app** | Swipe, Discover (grouped categories, filters, search), Applications (Overview analytics, searchable Database, Board, Emails) and Profile. Installable on your phone ("Add to Home screen"). |
| 🔎 **Real postings** | Jobs that arrive as a bare title get their full text from the employer's own page, then are scored against your current profile. "Verified" needs the employer's own words, not a job site's label, and no single company can fill the top of the list |
| ⚡ **Agents** | Swipe right to queue jobs, then press **Let agents apply**. The browser extension opens each job, clicks Apply, writes tailored answers, fills the form, attaches your CV and letter, and **submits only on standard forms when everything is answered**. Everything else is left filled for you to check. |
| 📬 **Gmail** | Reads replies (read-only), sorts them (confirmation, test, interview, rejection, offer or acceptance, request), updates each application and extracts dated tasks. |
| ⏰ **Reminders** | One Telegram message each morning: what's due today, in the next 3 days and this week, including weekly tasks. Nothing on empty days. |
| 📗 **Database** | Your applications are mirrored to a Google Sheet in your Drive, shared across devices, with CSV export. |

## Setup (about 30 minutes, all free)

1. **Fork or copy this repository** and keep it **public**: GitHub Pages and Actions are free for public repos.
   Your data stays private because everything personal is encrypted.
2. **Telegram:** message **@BotFather** → `/newbot` → copy the token → open your bot and press Start.
   Locally: copy `.env.example` to `.env`, add the token, then run `python -m agent.main --chat-id` to get your chat id.
3. **Free AI key:** https://aistudio.google.com/apikey (Gemini). Groq is an optional backup.
4. **Your CV:** put it in `cv/` (PDF, DOCX, MD or TXT), plus `cv/applicant.yaml` (the details forms ask for) and
   optionally `cv/profile.txt`. Then encrypt it: `python -m agent.secure lock`, and commit `cv.enc`.
   The `cv/` folder itself is never committed.
5. **Your targets:** edit `config.yaml`: `focus_places`, `categories` (titles per fit level), filters,
   `max_per_company`, sources and the curated programmes.
6. **GitHub secrets** (Settings → Secrets and variables → Actions):
   `DASHBOARD_PASSWORD` (long and unique), `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `GEMINI_API_KEY`,
   and optionally `ADZUNA_APP_ID` / `ADZUNA_APP_KEY` (free at developer.adzuna.com) and the Gmail ones below.
7. **GitHub Pages:** Settings → Pages → Source: **GitHub Actions**. Then Actions → *job-agent* → **Run workflow**.
   Your board is at `https://<user>.github.io/<repo>/`.

### Gmail + Google Sheet (optional, recommended)
1. Copy `agent/gmail_bridge_template.gs` and replace `__KEY__` with a long random secret.
2. Open https://script.google.com → New project → paste it → Save → **Run** once and allow access
   (read-only Gmail and one Google Sheet; "Advanced → Go to project" on the unverified-app screen, since it's your own script).
3. **Deploy → New deployment → Web app**, with *Execute as: Me* and *Who has access: Anyone*. Without the
   secret key it answers "forbidden".
4. Add secrets `GMAIL_WEBAPP_URL` (the web-app link) and `GMAIL_WEBAPP_KEY` (your secret).

### Browser extension (the agents)
See [extension/README.md](extension/README.md). Load it unpacked in Chrome or Opera, then enter your dashboard password once.

## How it runs
- `.github/workflows/job-agent.yml` knocks every 30 minutes. A small **gate** job lets a real run through only
  ~3 hours after the last one, because GitHub drops many scheduled runs when it's busy.
- Each run first runs **the test suite**: a broken change never touches your data or sends alerts.
- Sources are fetched **in parallel** with a deadline each (a slow site is skipped, never blocks the run).
- State (`state/`) is committed back: what you've already been sent, encrypted listings and replies,
  reminders and the run time.

| Command | |
|---|---|
| `python -m agent.main` | a full run (what GitHub runs) |
| `python -m agent.main --dry-run` | print matches, send nothing, change nothing |
| `python -m agent.main --test-telegram` | send a test message |
| `python -m agent.reminders` | preview the next week of morning reminders |
| `python -m agent.secure lock` / `unlock` | encrypt / decrypt your `cv/` folder |

## Rules the agents follow
- Only **your dashboard** can start them, and they only open normal web pages.
- They submit only on standard applicant-tracking forms (Greenhouse, Lever, Ashby, Workable, SmartRecruiters,
  Teamtailor, Recruitee), only when **every** required field is filled and the CV is attached, with **no CAPTCHA**,
  and at most **25 a day**.
- They tick "I have read the privacy notice" boxes only. Never marketing, talent-pool or "I certify" boxes.
- **Never on LinkedIn, Indeed or Glassdoor** (their rules ban bots).
- Answers come from your real CV. Nothing is invented, and visa questions are answered truthfully.

## Security
Public repo, private data: AES-256-GCM with PBKDF2 (600k rounds), a strict Content-Security-Policy on the website,
no password stored in the browser or the extension (a non-extractable key instead), only http(s) links, formula-safe
Google Sheet, pinned GitHub Actions, Dependabot and `pip-audit`. Details in [SECURITY.md](SECURITY.md).

## Development

```bash
pip install -r requirements-dev.txt
ruff check .          # lint, incl. security rules
python -m pytest      # ~100 Python + JavaScript tests (Node needed for the JS part)
```

| Path | |
|---|---|
| `agent/sources.py` | the 13 sources, parallel fetching with deadlines |
| `agent/match.py` | filters, categories, CV match + ATS keyword score |
| `agent/screen.py` | AI screening (chance, visa, fit) |
| `agent/tailor.py` | AI apply kits (ATS CV, cover letter, answers) and the study rules |
| `agent/gmail.py` · `agent/reminders.py` | email replies → statuses and tasks → morning digest |
| `agent/dashboard.py` · `dashboard_template.html` | the encrypted website (built every run) |
| `agent/main.py` | the run: fetch → score → screen → alert → website → Gmail → reminders |
| `extension/` | the browser extension (agents, autofill, PDF CV) |
| `tests/` | the test suite (also run by CI on every push) |
