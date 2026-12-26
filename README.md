# FrictionLabs

[![CI](https://github.com/Parth2632/frictionlabs/actions/workflows/ci.yml/badge.svg)](https://github.com/Parth2632/frictionlabs/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**AI personas that use your website the way your users might, and show you where they get stuck.**

Give FrictionLabs a URL, a goal in plain English ("buy the USB-C hub") and a description of your
audience ("first-time online shoppers, mostly over 40"). It creates personas that fit that audience,
sends each one through your site in a real browser, and writes a friction report: what went wrong,
who it affected, and the screenshots that show it. There is no site-specific code.

## Demo (4 minutes)

https://github.com/user-attachments/assets/d511e03a-1224-4846-b962-602a86c38b13

## Two ways to test

* **Full test:** AI testers try to reach your goal, and code then presses what they skipped.
* **Quick check:** no model. Code reads up to 8 pages of your site and reports faults such as nameless controls, low contrast and dead ends. It took under a minute on a small demo site and 4 to 6 minutes on larger public ones.

Reports can be copied as a GitHub issue, as a prompt for fixing the problem, or whole. Each report also lists the pages that were checked, and shows findings proved by code before the leads you should check yourself.

## Engineering highlights

* **An agent with guard rails.** A LangGraph loop picks from a closed, validated set of actions. Loop detection is plain code: after a persona retyped one field eleven times with slightly different text, a rule now blocks the third retype.
* **Evidence over opinion.** Rule-based detectors read what actually happened on each step. Findings that rest on the model's judgement are labelled as such.
* **Code presses what people skip.** After the personas, a prober with no model tries empty submits, dropdowns, tabs and the Back button on the pages they reached. It submits only on localhost, the demo sites and hosts you list; elsewhere it only follows harmless links.
* **Accessibility facts from axe-core.** On every page a persona reached, the definite violations of the [axe-core](https://github.com/dequelabs/axe-core) checker are added: low colour contrast, images with no description, a missing page language, blocked zoom and unnamed frames.
* **Proof on each finding.** On the demo sites the recorded steps are played back in a fresh browser with no model. A finding that happens again is marked **Replayed 2/2**, one that does not is dropped, and anything that cannot be replayed says **Unconfirmed**.
* **Access limits enforced in code.** The screen-reader persona cannot use an unnamed control and the keyboard-only persona cannot use one the Tab key skips, whatever the model decides.
* **Measured, not assumed.** Demo sites with planted bugs and an answer key, a clean control site for false alarms, and a resumable evaluation harness.
* **A job queue without extra infrastructure.** Workers claim jobs from Postgres with `FOR UPDATE SKIP LOCKED`, and the dashboard streams each step live.
* **Survives free-tier limits.** One model client handles rate limits, invalid JSON replies and a local Ollama fallback.
* **Tested.** 256 backend tests, run with lint and a frontend build on every push.

## Screenshots

| Describe your test | Pick or generate personas |
|---|---|
| ![Home page](docs/screenshots/home.png) | ![Persona selection](docs/screenshots/personas.png) |

| Watch it run | Read the report |
|---|---|
| ![Live run](docs/screenshots/live-run.png) | ![Report summary](docs/screenshots/report.png) |

![Findings with evidence](docs/screenshots/findings.png)

## Quick start

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/) and a language model, either:

* **Local (free, no limits):** install [Ollama](https://ollama.com) and run `ollama pull qwen2.5:7b-instruct` (4.7 GB), or
  For vision mode, also run `ollama pull qwen2.5vl:3b` (about 3 GB).
* **Hosted:** a free API key from [console.groq.com](https://console.groq.com) (tight daily limits).

```bash
git clone https://github.com/Parth2632/frictionlabs.git
cd frictionlabs
cp .env.example .env        # Windows: copy .env.example .env
docker compose up --build
```

For a local model, set `LLM_PROVIDER=ollama` in `.env`. For Groq, add your `GROQ_API_KEY` there.
For Gemini, set `LLM_PROVIDER=gemini` and `GEMINI_API_KEY`. Its free tier trains on what it is sent and
people may read it, so point it only at demo sites with fake data. We have not measured it yet.

Open **http://localhost:5173**, click a demo site, pick personas and press **Run test**.

| URL | What |
|---|---|
| http://localhost:5173 | Dashboard |
| http://localhost:8000/docs | API documentation |
| http://localhost:8080/checkout/ | Demo sites with planted bugs (`signup`, `checkout`, `settings`, `visual`, `mobile`, `control`) |

### Command line

You need Python 3.11 or newer and a `.env` file (see Quick start). With the database running
(`docker compose up -d db`):

```bash
cd backend
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -e ".[dev]" && playwright install chromium
alembic upgrade head                                   # create the database tables (first time)
python -m app.cli run --url https://example.com --goal "Find the contact page" \
    --personas generate --audience "small business owners" --max-steps 10 --fail-on 3    # exits with code 3 on a major problem
```

## What it finds

Buttons with no accessible name, vague error messages, hidden required fields, buttons that silently
do nothing, lost form input, dead ends, a broken Back button, controls that only a mouse can reach, and on phone screens, pages that
overflow and tap targets that are too small. It also records what a developer would see in DevTools: the
site's own script errors and failed requests, with the control that was in use. An experimental vision mode also sends screenshots to the model (see [Limitations](#limitations)).

## How well it works

Measured on 26 December 2026 with a 7B model (`qwen2.5:7b-instruct`) on a laptop, against demo sites
with known planted bugs: two testers, 18 steps each, with the **prober** (plain code that afterwards
presses buttons, tabs and dropdowns and uses Back) and replay on. Three runs; the middle result is
shown, with the range.

| | 18 planted bugs on 3 sites, plus a clean site | 8 planted bugs on 2 other demo sites |
|---|---|---|
| Bugs found | **13 (12 to 14), 72%** | 3 (3 to 4), 38% |
| of those, found by the AI personas | 5 (5 to 6) | 3 (3 to 4) |
| added only by code (prober and page checks) | 8 (7 to 8) | 0 (0 to 2) |
| Findings that match a planted bug | 100% | 80 to 90% |
| False alarms on the clean site | 0 | not applicable |
| Testers who finished the task | 4 of 8 | 0 of 4 |

**Who finds what matters.** On the sites it was built with, plain code finds more of the planted
bugs than the AI does, although it only looks at pages the personas reached. On the unseen sites the
personas found all 3 in the middle run. The three runs are saved in `eval/runs/2026-12-26/`;
`python eval/score_runs.py 2026-12-26` prints these figures again with no model.

On 14 public sites one tester finished 7 tasks (one run; two more sites refused automated visits in
`robots.txt`).

**Read these with care.** The samples are small and the model is not deterministic. The first column's
sites were used while building the tool, and the prober was improved by looking at what it missed on
them, so **72% is not what to expect on a site it has never seen**. The second column is closer to
that, though one earlier fix (filler words such as "sorry" read as a missing field) came from looking
at it. A bug counts only if the finding names both the right control and what is wrong with it. These
runs were made before the latest false-alarm fixes; the code-only checks give identical results on the
demo pages before and after. Older runs with other models are in [eval/results.md](eval/results.md);
they were made while the prompts still named some planted controls, so treat them as inflated.

**Final test on three sites never tried before** (postgresql.org, sqlite.org and W3C's
[inaccessible demo](https://www.w3.org/WAI/demos/bad/); one tester, one run, read-only tasks). The
tester reached the goal page on 2 of 3. The first two sites got no reports. On the W3C demo all 9
tester reports held up when checked in Chrome (nameless links, dropdowns, radio buttons and text
fields, and a missing analytics script that two of them describe), but it missed that page's other
documented barriers. The prober added about 27 reports there that were all that one script error,
once per link. That repeat was fixed after the test; the numbers here are from before the fix.

**Quick check on 12 public sites** (read-only). The doubtful findings were checked by hand, and the
false ones led to fixes: a header control reported once per page, and "dead ends" that were really
login walls, data feeds, pages still loading or a bot check. Findings went from 25 to 13 on debian.org,
10 to 3 on Hacker News and 6 to 1 on PyPI. Not every remaining finding has been checked, so there is no
accuracy figure for real sites.

**Which reports to believe.** The report has three lists: **confirmed by code** (seen again on a
fresh, read-only load of the page, or by replaying the steps), **check these yourself**, and **browser
errors** for developers. On 31 sites never used before (one page each, checked without a model), 5
reports were confirmed and all 5 were real when their HTML was read by hand. That is a small sample,
covering mostly controls with no accessible name; it is not a promise for every kind of report.

With **axe-core** added, one page each of 32 public sites gave 24 reports on 15 of them (16 had none,
1 timed out). All 24 held up when one example of each was checked by hand: contrast ratios worked out
again from the page's colours, and the HTML read for the rest. It added nothing on the demo sites.

Phone screens add checks for overflow and small tap targets. These run only at phone width, so a
phone persona finds those bugs and a desktop persona cannot.

## Limitations

* It misses over a quarter of the planted problems on the sites it was built with, and more than half on others. **Treat each finding as a lead to check, not a verdict.**
* Personas often run out of steps before finishing a task, and finished none on the two unseen demo sites.
* It has not been tried by outside users, and its accuracy on real public sites has not been measured.
* Simulated visitors do not replace watching real people.
* Vision mode has not yet shown a benefit. With the local `qwen2.5vl:3b` on the visual demo site (one run,
  3 planted bugs), it found 1 bug with screenshots and the same 1 without, using over twice the tokens.
  Larger vision models have not been measured.
* Anything behind a login or CAPTCHA is out of scope.
* Replay repeats every submit, so it runs only on localhost, the demo sites and hosts you list in `REPLAY_SAFE_HOSTS`. Elsewhere findings stay **Unconfirmed**.
* The keyboard check sees controls marked as buttons, links, switches or checkboxes. A clickable `div` with no role is not listed at all.

## Credits

The accessibility rules are [axe-core](https://github.com/dequelabs/axe-core) 4.14.1 by Deque Systems,
included unchanged under the Mozilla Public License 2.0 (`backend/app/vendor/axe/`).

Ideas borrowed from other work, built fresh here with no code copied:

* **Mutation testing** and **GUITAR-Bench**: plant a fault on a working page and keep it only if it shows on the broken copy and not the clean one (the bug factory).
* **WebTestPilot**: state what an action should do, then let code check the page instead of asking a model whether it looks right.
* **UXCascade**: replay recorded steps to see whether a problem happens again.
* **labrats**: enforce a tester's limits in the tool rather than only in the prompt.

## How it works

```mermaid
flowchart LR
  U[Dashboard<br/>React + TypeScript] -- REST + live events --> A[FastAPI]
  A -- add job --> P[(PostgreSQL)]
  W[Worker] -- claim job --> P
  W --> G
  subgraph G[For each persona: LangGraph loop]
    direction LR
    pl[plan] --> pe[look] --> de[decide] --> ac[act] --> re[reflect] --> pe
  end
  G -- Playwright --> S[(Website under test)]
  G --> L[Model: Ollama or Groq]
  W --> AG[Rule detectors] --> P
```

* **The persona reads the page as text**: headings, visible text, and a numbered list of controls with
  their accessible names. It chooses from a fixed set of actions and never writes code or selectors.
* **Friction comes from behaviour**, such as an error appearing or a click doing nothing, because small
  models rarely admit they are confused. Findings that do rest on the model's judgement are marked "check this".
* **Personas differ in code, not just wording**: patience sets the step budget, and a screen-reader
  persona cannot use a control that has no name.
* **Postgres is also the job queue** (`SELECT ... FOR UPDATE SKIP LOCKED`), so there is no extra service to run.

## Project layout

```
backend/app/agent/      the persona loop: perception, actions, memory, prompts
backend/app/analysis/   detectors and the report
backend/app/api/        REST API and live progress
backend/app/llm/        Groq, Gemini and Ollama client
frontend/               dashboard
eval/                   demo sites, answer keys, scoring
```

Tests: `cd backend && pytest` (needs the database running). Deployment files: `render.yaml` and `frontend/vercel.json`.

## GitHub Action (experimental)

`action.yml` is meant to test a pull request's preview site, comment the report and fail the check above
a chosen severity. It has not yet been run on a real pull request. See [examples/demo-site](examples/demo-site).

## Safety

* Honours `robots.txt`, waits between actions, and caps steps, tokens and time.
* Uses made-up data only.
* A page that asks for bank card details, a CAPTCHA or a login ends the run. This is checked in code
  before the model sees the page. Card fields inside third-party frames are not read, and the agent
  cannot type into them.
* The card check looks at fields, not buttons: do not point it at a site where one click can buy something.
* On a public deployment set `ALLOW_PRIVATE_TARGETS=false`. The browser then refuses requests to private
  addresses, redirects included. DNS rebinding is not covered, so block private ranges in the firewall too.
* **Only test sites you own or have permission to test.**

## License

[MIT](LICENSE)
