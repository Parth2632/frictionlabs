import { useEffect, useState } from 'react'
import { api } from '../api'
import EvalSection from '../components/EvalSection'
import { Button, Card, ErrorNote, OutcomeBadge } from '../components/ui'

// Ready-made targets: the planted-bug benchmark sites, so the dashboard can be tried with no
// real website. Goals/audiences match eval/ground_truth.
const DEMOS = [
  { name: 'Sign-up flow', path: '/signup/', goal: 'Create a new Acme Notes account using made-up test details.', audience: 'College students, many of them using a notes app for the first time.' },
  { name: 'Checkout flow', path: '/checkout/', goal: 'Buy the USB-C Hub with cash on delivery and place the order, using made-up test details.', audience: 'First-time online shoppers, mostly over 40, not very comfortable with technology.' },
  { name: 'Settings page', path: '/settings/', goal: "Change the display name to 'Sam Test', save it, and make sure marketing emails are switched off.", audience: 'Non-technical adults, some of whom use a screen reader.' },
  { name: 'Clean control site', path: '/control/', goal: 'Subscribe to the Maple Weekly newsletter using a made-up email address.', audience: 'General readers of a local newsletter.' },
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
        <h1 className="text-3xl font-bold tracking-tight">Find where real users get stuck</h1>
        <p className="mt-2 max-w-2xl text-slate-600">
          Give a URL, a goal and the audience you build for. FrictionLabs creates personas that match
          that audience, sends each through your site in a real browser, and reports every point of
          friction with the evidence.
        </p>
      </div>

      <Card className="space-y-4">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-slate-500">Try a demo site:</span>
          {DEMOS.map((d) => (
            <button key={d.name} className="rounded-full border border-slate-300 px-3 py-1 hover:bg-indigo-50"
              onClick={() => { setUrl(base + d.path); setGoal(d.goal); setAudience(d.audience) }}>
              {d.name}
            </button>
          ))}
        </div>
        <label className="block text-sm font-medium">Website URL
          <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://example.com"
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
        </label>
        <label className="block text-sm font-medium">What should a visitor accomplish?
          <input value={goal} onChange={(e) => setGoal(e.target.value)}
            placeholder="Find the price of the basic plan and start a free trial"
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
        </label>
        <label className="block text-sm font-medium">Who are your users?
          <textarea value={audience} onChange={(e) => setAudience(e.target.value)} rows={2}
            placeholder="Small-business owners in their 50s, not very technical, mostly on laptops"
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
        </label>
        <ErrorNote message={error} />
        <div className="flex items-center gap-3">
          <Button onClick={submit} disabled={!ready || busy}>{busy ? 'Creating…' : 'Continue to personas'}</Button>
          <span className="text-xs text-slate-500">
            Only use sites you own or may test. Runs use fake data, never submit payments, and stop at
            login walls and CAPTCHAs.
          </span>
        </div>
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
