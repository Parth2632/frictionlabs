import { useEffect, useState } from 'react'
import { API, api, type LiveStep, type PersonaProgress, type Report } from '../api'
import ReportView from '../components/Report'
import { ErrorNote, Hint, OutcomeBadge, Stepper } from '../components/ui'
import { useReveal } from '../motion'
import { praise } from '../praise'

export default function RunPage({ id }: { id: number }) {
  const [status, setStatus] = useState('queued')
  const [goal, setGoal] = useState('')
  const [personas, setPersonas] = useState<PersonaProgress[]>([])
  const [steps, setSteps] = useState<LiveStep[]>([])
  const [report, setReport] = useState<Report | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [missing, setMissing] = useState(false)
  const [watched, setWatched] = useState(false) // saw it running, and not yet praised for it

  useEffect(() => {
    // Remembered in the browser, so leaving and coming back to a finished run still counts.
    const key = `pip-watched-${id}`
    const notice = (s: string) => { if (s === 'queued' || s === 'running') localStorage.setItem(key, '1') }
    api.run(id).then((r) => { notice(r.status); setGoal(r.goal); setStatus(r.status); setPersonas(r.personas) })
      .catch((e: Error) => { setError(e.message); setMissing(true) })
    // Server-sent events: the API pushes each step the moment the worker commits it.
    const es = new EventSource(`${API}/test-runs/${id}/stream`)
    es.addEventListener('step', (e) => setSteps((prev) => [...prev, JSON.parse((e as MessageEvent).data)]))
    es.addEventListener('progress', (e) => {
      const d = JSON.parse((e as MessageEvent).data)
      notice(d.status); setStatus(d.status); setPersonas(d.personas)
    })
    es.addEventListener('end', async (e) => {
      es.close()
      const final = JSON.parse((e as MessageEvent).data).status
      setStatus(final)
      if (final === 'done' && localStorage.getItem(key)) {
        localStorage.removeItem(key) // once per run, never again
        setWatched(true)
      }
      try { setReport(await api.report(id)) } catch (err) { setError((err as Error).message) }
    })
    es.onerror = () => { if (es.readyState === EventSource.CLOSED) es.close() }
    return () => es.close()
  }, [id])

  // Seen from another tab, so nobody has to keep coming back to look.
  useEffect(() => {
    if (status === 'queued' || status === 'running') document.title = 'Testing… · FrictionLabs'
    else if (status === 'done') document.title = '✓ Report ready · FrictionLabs'
    return () => { document.title = 'FrictionLabs' }
  }, [status])

  const root = useReveal(steps.length)

  // A run that could not be loaded must not sit there looking "queued" forever.
  if (missing) {
    return (
      <div className="space-y-3">
        <a href="#/" className="text-sm text-indigo-600 hover:underline">← New test</a>
        <ErrorNote message={error} />
      </div>
    )
  }

  const live = status === 'queued' || status === 'running'
  // A wait with no end in sight feels longer. Testers take about 2 minutes each on a local model
  // (measured), and the code checks that follow would otherwise look like a stall.
  const waiting = personas.filter((p) => !p.outcome).length
  const left = !personas.length ? 'Checking pages with code. This can take a few minutes on a large site.'
    : waiting ? `About ${waiting * 2} minutes of testing left, often less on a faster model.`
      : 'Testers are done. Now the pages are being checked by code, usually under a minute.'
  return (
    <div ref={root} className="space-y-6">
      <div>
        <a href="#/" className="text-sm text-indigo-600 hover:underline">← New test</a>
        <h1 className="mt-1 text-2xl font-bold">Run #{id}</h1>
        <p className="text-slate-600">{goal}</p>
      </div>
      <Stepper current={3} />
      {live && (
        <Hint>
          <b>{left} </b>{personas.length > 0 && 'Testers browse one at a time and each step appears below. '}
          You can leave this page and come back from <b>Recent runs</b> on the home page.
        </Hint>
      )}
      {report && (
        <Hint>
          {watched ? praise(report.friction.length, report.summary.personas === 0)
            : 'Problems are listed worst first. Check each against its screenshot, because this tool can be wrong.'}
        </Hint>
      )}
      <ErrorNote message={error} />
      {status === 'failed' && <ErrorNote message="This run failed (the model may have been unavailable). Partial steps are shown below." />}

      <div className="flex flex-wrap items-center gap-3">
        <span className={`rounded-full px-3 py-1 text-sm font-semibold ${live ? 'bg-sky-100 text-sky-800' : 'bg-slate-100 text-slate-700'}`}>
          {live && <span className="mr-1.5 inline-block h-2 w-2 animate-pulse rounded-full bg-sky-500" />}{status}
        </span>
        {personas.map((p) => (
          <span key={p.persona_run_id} className="flex items-center gap-2 text-sm">
            {p.name} <span className="text-slate-400">
              {live && !p.outcome && p.step_limit ? `step ${p.steps} of up to ${p.step_limit}` : `${p.steps} steps`}
            </span> <OutcomeBadge outcome={p.outcome} />
          </span>
        ))}
      </div>

      {report ? <ReportView report={report} /> : (
        <div>
          <h2 className="mb-3 text-lg font-semibold">Live steps</h2>
          {steps.length === 0 && <p className="text-sm text-slate-500">{live ? 'Waiting for the worker to pick this up…' : 'No steps recorded.'}</p>}
          <ol className="grid gap-2 xl:grid-cols-2">
            {[...steps].reverse().map((s) => (
              <li key={s.id} data-reveal className="flex gap-3 rounded-lg border border-slate-200 bg-white p-3 text-sm">
                {s.screenshot_url && <img src={API + s.screenshot_url} alt="" className="h-16 w-28 rounded border object-cover object-top"
                  // As in the report: a screenshot that is gone is hidden, not shown broken.
                  onError={(e) => { e.currentTarget.style.display = 'none' }} />}
                <div className="min-w-0">
                  <p><b>{s.persona}</b> · step {s.step} · {s.action.type} {s.confusion > 0 && <span className="text-amber-600">(confused: {s.confusion}/3)</span>}</p>
                  <p className="text-slate-600">{s.intent}</p>
                  <p className={s.outcome?.startsWith('ok') ? 'text-slate-400' : 'text-red-600'}>{s.outcome}</p>
                </div>
              </li>
            ))}
          </ol>
        </div>
      )}
    </div>
  )
}
