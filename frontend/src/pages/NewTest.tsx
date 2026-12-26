import { useEffect, useState } from 'react'
import { api } from '../api'
import EvalSection from '../components/EvalSection'
import Pip from '../components/Pip'
import StuckReplay from '../components/StuckReplay'
import Typed from '../components/Typed'
import { Button, Card, ErrorNote } from '../components/ui'
import { prefersReducedMotion, useReveal } from '../motion'

// Ready-made targets: the planted-bug benchmark sites, so the dashboard can be tried with no
// real website. Goals/audiences match eval/ground_truth.
const DEMOS = [
  { name: 'Sign-up flow', about: 'Create an account in a notes app', path: '/signup/', goal: 'Create a new Acme Notes account using made-up test details.', audience: 'College students, many of them using a notes app for the first time.' },
  { name: 'Checkout flow', about: 'Buy a gadget with cash on delivery', path: '/checkout/', goal: 'Buy the USB-C Hub with cash on delivery and place the order, using made-up test details.', audience: 'First-time online shoppers, mostly over 40, not very comfortable with technology.' },
  { name: 'Settings page', about: 'Rename yourself and stop the emails', path: '/settings/', goal: "Change the display name to 'Sam Test', save it, and make sure marketing emails are switched off.", audience: 'Non-technical adults, some of whom use a screen reader.' },
  { name: 'Clean control site', about: 'No planted bugs, for comparison', path: '/control/', goal: 'Subscribe to the Maple Weekly newsletter using a made-up email address.', audience: 'General readers of a local newsletter.' },
]

const HOW = [
  ['Describe one task', 'The site, what a visitor should get done, and who your visitors are.'],
  ['Personas try it', 'Each one browses in its own real browser, with its own patience and habits.'],
  ['Read the report', 'Problems ranked by severity, with the steps and screenshots behind each one.'],
] as const

export default function NewTest() {
  const [url, setUrl] = useState('')
  const [audience, setAudience] = useState('')
  const [goal, setGoal] = useState('')
  const [base, setBase] = useState('http://localhost:8080')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [runs, setRuns] = useState<Awaited<ReturnType<typeof api.runs>>>([])

  useEffect(() => {
    api.config().then((c) => setBase(c.benchmark_base_url)).catch(() => {})
    api.runs().then(setRuns).catch(() => {})
  }, [])

  const root = useReveal(runs.length)
  const scrollToForm = () => {
    const form = document.getElementById('start')
    form?.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth' })
    form?.querySelector('input')?.focus({ preventScroll: true })
  }
  const fillDemo = (d: (typeof DEMOS)[number]) => { setUrl(base + d.path); setGoal(d.goal); setAudience(d.audience) }

  async function quickCheck() {
    setBusy(true)
    setError(null)
    try {
      const project = await api.createProject({ base_url: url.trim(), audience_description: audience.trim() || 'any visitor' })
      const run = await api.startRun({ project_id: project.id, goal: goal.trim() || 'Look around the site',
        persona_ids: [], strategy: 'persona_rules', quick: true })
      window.location.hash = `#/runs/${run.id}`
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  async function submit() {
    setBusy(true)
    setError(null)
    try {
      const project = await api.createProject({ base_url: url.trim(), audience_description: audience.trim() })
      window.location.hash = `#/projects/${project.id}?goal=${encodeURIComponent(goal)}`
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const ready = url.trim().length > 0 && audience.trim().length >= 3 && goal.trim().length >= 3

  const field = 'mt-1.5 w-full rounded-lg border border-slate-300 bg-slate-50 px-3.5 py-2.5 font-normal outline-none focus:border-indigo-500'
  const help = 'mt-1 block text-xs font-normal text-slate-500'

  return (
    <div ref={root} className="space-y-16">
      {/* Wide screens: the pitch and an example side by side, so the page uses its width. */}
      <section className="pt-6 lg:pt-8">
        <div className="grid items-center gap-12 lg:grid-cols-2">
        <div className="text-center lg:text-left">
        <h1 data-reveal className="font-display text-5xl font-semibold leading-[1.04] sm:text-7xl lg:text-6xl xl:text-7xl">
          See where visitors <span className="block text-indigo-500"><Typed text="get stuck." /></span>
        </h1>
        <p data-reveal className="mx-auto mt-5 max-w-xl text-lg text-slate-500 lg:mx-0 xl:text-xl">
          AI personas try a task on your website in a real browser. You get a list of what tripped
          them up, with the steps and screenshots to check it yourself.
        </p>
        <div data-reveal className="mt-7 flex flex-wrap justify-center gap-3 lg:justify-start">
          <Button onClick={scrollToForm}>Test your site</Button>
          <Button variant="secondary" onClick={() => { fillDemo(DEMOS[0]); scrollToForm() }}>Try a demo</Button>
        </div>
        </div>
        <div id="examples" className="mx-auto w-full max-w-2xl scroll-mt-20">
          <StuckReplay />
        </div>
        </div>
        <div className="mt-2"><Pip onGo={(to) => {
          if (to === 'demo') { fillDemo(DEMOS[0]); scrollToForm() }
          else if (to === 'form') scrollToForm()
          else document.getElementById('examples')?.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth' })
        }} /></div>
      </section>

      <section id="start" className="grid scroll-mt-20 gap-6 lg:grid-cols-[3fr_2fr]">
        <Card className="space-y-5 sm:p-6">
          <h2 className="text-lg font-semibold">Start a test</h2>
          <label className="block text-sm font-medium">Website URL
            <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://example.com" className={field} />
            <span className={help}>The page the testers start on, including https://</span>
          </label>
          <label className="block text-sm font-medium">What should a visitor accomplish?
            <input value={goal} onChange={(e) => setGoal(e.target.value)}
              placeholder="Find the price of the basic plan and start a free trial" className={field} />
            <span className={help}>One task, in plain words, as you would ask a friend.</span>
          </label>
          <label className="block text-sm font-medium">Who are your users?
            <textarea value={audience} onChange={(e) => setAudience(e.target.value)} rows={2}
              placeholder="Small-business owners in their 50s, not very technical, mostly on laptops" className={field} />
            <span className={help}>Age, comfort with technology, any access needs.</span>
          </label>
          <ErrorNote message={error} />
          <div className="flex flex-wrap items-center gap-3">
            <Button onClick={submit} disabled={!ready || busy}>{busy ? 'Creating…' : 'Choose personas →'}</Button>
            <Button variant="secondary" onClick={quickCheck} disabled={!url.trim() || busy}>Quick check</Button>
            {!ready && <span className="text-xs text-slate-500">Testers need all three fields. A quick check needs only the URL.</span>}
          </div>
          <p className="text-xs text-slate-500">
            A quick check has no testers. It reads up to 8 pages with code, in under a minute on a small demo site and 4 to 6 minutes on a larger public one. It found about
            half of the bugs we planted on demo sites, against about seven in ten with a full test, which adds testers.
          </p>
          <p className="text-xs text-slate-500">
            Only test sites you own or may test. Runs use fake data, and stop at card forms, login
            walls and CAPTCHAs.
          </p>
        </Card>

        <div>
          <h2 className="text-lg font-semibold">Or try a demo site</h2>
          <p className="mt-1 text-sm text-slate-500">Picking one fills in the form.</p>
          <div className="mt-4 space-y-3">
            {DEMOS.map((d) => (
              <button key={d.name} type="button" aria-pressed={url === base + d.path}
                className={`block w-full rounded-xl border px-4 py-3 text-left hover:border-indigo-300 ${url === base + d.path ? 'border-indigo-500 bg-indigo-50' : 'border-slate-200 bg-white'}`}
                onClick={() => fillDemo(d)}>
                <span className="block text-sm font-semibold">{d.name}</span>
                <span className="block text-sm text-slate-500">{d.about}</span>
              </button>
            ))}
          </div>
        </div>
      </section>

      <section aria-labelledby="how">
        <h2 id="how" className="font-display text-3xl font-semibold">How it works</h2>
        <ol className="mt-5 grid gap-6 sm:grid-cols-3">
          {HOW.map(([title, text], i) => (
            <li key={title} data-reveal className="border-t border-slate-200 pt-4">
              <span className="text-sm font-semibold text-indigo-500">{i + 1}</span>
              <h3 className="mt-1 font-semibold">{title}</h3>
              <p className="mt-1 max-w-[45ch] text-sm text-slate-500">{text}</p>
            </li>
          ))}
        </ol>
      </section>

      <EvalSection />

      {runs.length > 0 && (
        <details>
          <summary className="w-fit cursor-pointer text-lg font-semibold">Recent runs</summary>
          <div className="mt-3 space-y-2">
            {runs.slice(0, 5).map((r) => (
              <a key={r.id} href={`#/runs/${r.id}`}
                className="flex items-center justify-between rounded-lg border border-slate-200 bg-white px-4 py-3 hover:border-indigo-300">
                <span className="truncate pr-4"><b>#{r.id}</b> {r.goal} <span className="text-slate-400">· {r.url}</span></span>
                <span className="text-xs text-slate-500">{r.status === 'done' ? 'report ready' : r.status}</span>
              </a>
            ))}
          </div>
        </details>
      )}
    </div>
  )
}
