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

## Engineering highlights

* **An agent with guard rails.** A LangGraph loop picks from a closed, validated set of actions. Loop detection is plain code: after a persona retyped one field eleven times with slightly different text, a rule now blocks the third retype.
* **Evidence over opinion.** Rule-based detectors read what actually happened on each step. Findings that rest on the model's judgement are labelled as such.
* **Proof on each finding.** On the demo sites the recorded steps are played back in a fresh browser with no model. A finding that happens again is marked **Replayed 2/2**, one that does not is dropped, and anything that cannot be replayed says **Unconfirmed**.
* **Access limits enforced in code.** The screen-reader persona cannot use an unnamed control and the keyboard-only persona cannot use one the Tab key skips, whatever the model decides.
* **Measured, not assumed.** Demo sites with planted bugs and an answer key, a clean control site for false alarms, and a resumable evaluation harness.
* **A job queue without extra infrastructure.** Workers claim jobs from Postgres with `FOR UPDATE SKIP LOCKED`, and the dashboard streams each step live.
* **Survives free-tier limits.** One model client handles rate limits, invalid JSON replies and a local Ollama fallback.
* **Tested.** 185 backend tests, run with lint and a frontend build on every push.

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

Measured with a 7B model (`qwen2.5:7b-instruct`) on a laptop, against demo sites with known planted bugs:

| Measure | Result |
|---|---|
| Planted bugs found (18 bugs across 3 sites) | 7 of 18 (39%) |
| Findings that match a planted bug (clean site included) | 64% |
| False alarms on the clean site | 1 per run |
| Testers who completed the task on the demo sites | 0 of 8 |
| Real public sites where the tester ended on the right page | 6 of 14 |
| Planted bugs found on 2 unseen sites, never used for tuning (8 bugs) | 0 of 8 |

Full tables, every model tried and the method are in [eval/results.md](eval/results.md). In the demo-site table,
only the `qwen2.5:7b-instruct` row is current: the other rows were run while the prompts still named some
of the planted controls, so treat them as inflated.

**Read these with care.** One run each, small samples, and the model is not deterministic. The demo
sites were also used during development, so expect weaker results on unfamiliar sites. A bug counts
only if the finding names both the right control and what is wrong with it.

Phone screens add checks for overflow and small tap targets. These run only at phone width, so a
phone persona finds those bugs and a desktop persona cannot.

## Limitations

* It misses more than half of the planted problems. **Treat each finding as a lead to check, not a verdict.**
* Personas usually run out of steps before finishing a task.
* On real public sites most findings were false alarms when checked by hand.
* Simulated visitors do not replace watching real people.
* Vision mode has not yet shown a benefit. With the local `qwen2.5vl:3b` on the visual demo site (one run,
  3 planted bugs), it found 1 bug with screenshots and the same 1 without, using over twice the tokens.
  Larger vision models have not been measured.
* Anything behind a login or CAPTCHA is out of scope.
* Replay repeats every submit, so it runs only on localhost, the demo sites and hosts you list in `REPLAY_SAFE_HOSTS`. Elsewhere findings stay **Unconfirmed**.
* The keyboard check sees controls marked as buttons, links, switches or checkboxes. A clickable `div` with no role is not listed at all.

## Credits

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
backend/app/llm/        Groq and Ollama client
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
