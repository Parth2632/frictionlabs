import { useEffect, useState } from 'react'
import { api } from '../api'
import EvalSection from '../components/EvalSection'
import { Button, Card, ErrorNote, Hint, OutcomeBadge, Stepper } from '../components/ui'

// Ready-made targets: the planted-bug benchmark sites, so the dashboard can be tried with no
// real website. Goals/audiences match eval/ground_truth.
const DEMOS = [
  { name: 'Sign-up flow', icon: '📝', about: 'Create an account in a notes app', path: '/signup/', goal: 'Create a new Acme Notes account using made-up test details.', audience: 'College students, many of them using a notes app for the first time.' },
  { name: 'Checkout flow', icon: '🛒', about: 'Buy a gadget with cash on delivery', path: '/checkout/', goal: 'Buy the USB-C Hub with cash on delivery and place the order, using made-up test details.', audience: 'First-time online shoppers, mostly over 40, not very comfortable with technology.' },
  { name: 'Settings page', icon: '⚙️', about: 'Rename yourself and stop the emails', path: '/settings/', goal: "Change the display name to 'Sam Test', save it, and make sure marketing emails are switched off.", audience: 'Non-technical adults, some of whom use a screen reader.' },
  { name: 'Clean control site', icon: '✅', about: 'No planted bugs, for comparison', path: '/control/', goal: 'Subscribe to the Maple Weekly newsletter using a made-up email address.', audience: 'General readers of a local newsletter.' },
]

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

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-4xl font-bold tracking-tight">
          Find where real users{' '}
          <span className="bg-gradient-to-r from-[#a5b4fc] to-[#38bdf8] bg-clip-text text-transparent">get stuck</span>
        </h1>
        <p className="mt-3 max-w-2xl text-slate-600">
          AI testers that match your audience try to finish a task on your website, in a real browser.
          You get a list of what tripped them up, with screenshots.
        </p>
      </div>

      <div className="grid gap-3 sm:grid-cols-3">
        {[['🌐', '1. Describe', 'Give the website, the task, and who your users are.'],
          ['🧑‍🤝‍🧑', '2. Pick testers', 'Choose AI personas, or have them made for your audience.'],
          ['📋', '3. Read the report', 'Watch them browse, then see each problem and its evidence.']].map(([icon, title, text]) => (
          <Card key={title}>
            <div aria-hidden className="text-2xl">{icon}</div>
            <h2 className="mt-2 font-semibold">{title}</h2>
            <p className="mt-1 text-sm text-slate-500">{text}</p>
          </Card>
        ))}
      </div>

      <Stepper current={1} />
      <Hint><b>First time here?</b> Click one of the demo sites below. It fills in the whole form, then press <b>Continue</b>.</Hint>

      <Card className="space-y-5">
        <div>
          <h2 className="mb-2 text-sm font-semibold">Try a demo site</h2>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
            {DEMOS.map((d) => {
              const on = url === base + d.path
              return (
                <button key={d.name} type="button" aria-pressed={on}
                  className={`rounded-xl border p-3 text-left transition hover:border-indigo-600 hover:bg-indigo-50 ${on ? 'border-indigo-600 bg-indigo-50' : 'border-slate-300'}`}
                  onClick={() => { setUrl(base + d.path); setGoal(d.goal); setAudience(d.audience) }}>
                  <span aria-hidden className="text-xl">{d.icon}</span>
                  <span className="mt-1 block text-sm font-semibold">{d.name}</span>
                  <span className="block text-xs text-slate-500">{d.about}</span>
                </button>
              )
            })}
          </div>
        </div>
        <div className="text-center text-xs uppercase tracking-wide text-slate-400">or test your own site</div>
        <label className="block text-sm font-medium">Website URL
          <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://example.com"
            className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2" />
          <span className="mt-1 block text-xs font-normal text-slate-500">The page the testers start on, including https://</span>
        </label>
        <label className="block text-sm font-medium">What should a visitor accomplish?
          <input value={goal} onChange={(e) => setGoal(e.target.value)}
            placeholder="Find the price of the basic plan and start a free trial"
            className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2" />
          <span className="mt-1 block text-xs font-normal text-slate-500">One task, in plain words, as you would ask a friend.</span>
        </label>
        <label className="block text-sm font-medium">Who are your users?
          <textarea value={audience} onChange={(e) => setAudience(e.target.value)} rows={2}
            placeholder="Small-business owners in their 50s, not very technical, mostly on laptops"
            className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2" />
          <span className="mt-1 block text-xs font-normal text-slate-500">Age, comfort with technology, any access needs.</span>
        </label>
        <ErrorNote message={error} />
        <div className="flex flex-wrap items-center gap-3">
          <Button onClick={submit} disabled={!ready || busy}>{busy ? 'Creating…' : 'Continue to personas →'}</Button>
          {!ready && <span className="text-xs text-slate-500">Fill in all three fields to continue.</span>}
        </div>
        <p className="text-xs text-slate-500">
          Only use sites you own or may test. Runs use fake data, and stop at card forms, login walls
          and CAPTCHAs.
        </p>
      </Card>

      <EvalSection />

      {runs.length > 0 && (
        <div>
          <h2 className="mb-3 text-lg font-semibold">Recent runs</h2>
          <div className="space-y-2">
            {runs.map((r) => (
              <a key={r.id} href={`#/runs/${r.id}`}
                className="flex items-center justify-between rounded-lg border border-slate-200 bg-white px-4 py-3 hover:border-indigo-300">
                <span className="truncate pr-4"><b>#{r.id}</b> {r.goal} <span className="text-slate-400">· {r.url}</span></span>
                <OutcomeBadge outcome={r.status === 'done' ? 'completed' : r.status === 'failed' ? 'gave_up' : null} />
              </a>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
