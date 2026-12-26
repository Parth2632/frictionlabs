import { useRef, useState } from 'react'
import { API, type Friction, type Report, type TimelineStep } from '../api'
import CopyButton from './CopyButton'
import CountUp from './CountUp'
import { findingIssue, fixPrompt, reportMarkdown } from '../share'
import { Card, OutcomeBadge, SeverityBadge, label } from './ui'
import { useReveal } from '../motion'

// Marks the control the finding is about. The box is in fractions of the picture.
function Mark({ box }: { box?: number[] | null }) {
  if (!box) return null
  const [x, y, w, h] = box.map((v) => `${v * 100}%`)
  return <span aria-hidden="true" className="pointer-events-none absolute rounded border-[3px] border-[#ff3b4e] shadow-[0_0_0_2px_rgba(0,0,0,0.55)]"
    style={{ left: x, top: y, width: w, height: h }} />
}

function Shot({ url, caption, box, small }: { url: string | null; caption?: string; box?: number[] | null; small?: boolean }) {
  const [open, setOpen] = useState(false)
  const thumb = useRef<HTMLButtonElement>(null)
  if (!url) return null
  const close = () => { setOpen(false); thumb.current?.focus() }
  return (
    <>
      <button type="button" ref={thumb} onClick={() => setOpen(true)} aria-label={`Enlarge ${caption ?? 'screenshot'}`}
        className="block cursor-zoom-in rounded focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-500">
        <span className="relative block">
          <img src={API + url} alt={`${caption ?? 'screenshot'}${box ? ', with the control marked' : ''}`} loading="lazy"
            className={`rounded border border-slate-200 ${small ? 'h-28 w-44 object-cover object-top' : 'h-auto max-h-80 w-auto max-w-full'}`}
            // Screenshots can be gone (cleaned up, or taken on another machine): hide, don't break.
            onError={(e) => { e.currentTarget.closest('button')!.style.display = 'none' }} />
          <Mark box={box} />
        </span>
      </button>
      {open && (
        <button type="button" autoFocus onClick={close} aria-label="Close screenshot"
          onKeyDown={(e) => { if (e.key === 'Escape') close(); if (e.key === 'Tab') e.preventDefault() }}
          className="fixed inset-0 z-50 flex cursor-zoom-out items-center justify-center bg-black/70 p-6">
          <span className="relative block">
            <img src={API + url} alt={caption ?? 'screenshot'} className="max-h-[90vh] max-w-full rounded shadow-xl" />
            <Mark box={box} />
          </span>
        </button>
      )}
    </>
  )
}

// Proved by code, a guess to check, or something only a developer would notice.
const DEV = ['code_error', 'failed_request']
const proved = (f: Friction) => !!f.replay && !f.replay.startsWith('0/')

const LEADS = 'Check these yourself'

const SHELVES: { title: string; note: string; has: (f: Friction) => boolean }[] = [
  { title: 'Confirmed by code', note: 'Seen again on a fresh load or by replaying the steps.',
    has: (f) => proved(f) && !DEV.includes(f.category) },
  { title: LEADS, note: 'Seen once, or a judgement. Some will be wrong.',
    has: (f) => !proved(f) && !DEV.includes(f.category) },
  { title: 'Browser errors, for developers', note: 'Real errors the browser logged. Visitors may not notice them.',
    has: (f) => DEV.includes(f.category) },
]

function FrictionCard({ f, total, url }: { f: Friction; total: number; url: string }) {
  return (
    <Card>
      <div className="flex flex-wrap items-center gap-2">
        <SeverityBadge level={f.severity} />
        <span className="font-semibold capitalize">{label(f.category)}</span>
        <span className="text-sm text-slate-500">on <code>{f.page}</code></span>
        {proved(f) ? (
          <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-semibold text-emerald-800"
            title={f.replay === 'checked' ? 'The page was loaded again, untouched, and it was still there.'
              : 'The recorded steps were played again in a fresh browser, and it happened again.'}>
            {f.replay === 'checked' ? '✓ Checked again' : `✓ Replayed ${f.replay}`}
          </span>
        ) : (
          <span className="rounded-full border border-slate-300 px-2.5 py-0.5 text-xs text-slate-500"
            title={f.replay ? 'Replaying the steps did not settle it either way.'
              : 'A second page load cannot prove this kind, and replay runs only on sites marked as safe.'}>
            Unconfirmed
          </span>
        )}
        {f.judged_by_model && (
          <span className="rounded-full border border-dashed border-slate-400 px-2.5 py-0.5 text-xs text-slate-600"
            title="A model judged this from what it read or saw. It is wrong more often than the rule-based findings.">
            Model’s judgement: check this
          </span>
        )}
        <span className="ml-auto rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-600">
          {f.persona_hits ? `hit ${f.persona_hits} of ${total} personas` : f.description.startsWith('Page check:') ? 'found by page check' : 'found by probe'}
        </span>
      </div>
      <p className="mt-2 text-sm"><b>Where:</b> {f.element}</p>
      <p className="mt-1 max-w-[75ch] text-sm text-slate-700">{f.description}</p>
      {f.fix && <p className="mt-1 text-sm"><b>Suggested fix:</b> {f.fix}</p>}
      <p className="mt-1 text-xs text-slate-500">
        {f.personas.join(', ')}{f.audience_note ? ` · ${f.audience_note}` : ''}
      </p>
      <div className="mt-3 flex flex-wrap gap-3">
        {f.evidence.map((e) => (
          <figure key={e.step_id} className="max-w-md text-xs text-slate-500">
            <Shot url={e.screenshot_url} box={e.box} caption={`${e.persona} step ${e.step_number}`} />
            <figcaption className="mt-1">{e.persona}, step {e.step_number}: {e.action.type}</figcaption>
          </figure>
        ))}
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        <CopyButton label="Copy as issue" text={() => findingIssue(f, url)} />
        <CopyButton label="Copy fix prompt" text={() => fixPrompt(f, url)} />
      </div>
    </Card>
  )
}

function Timeline({ name, steps }: { name: string; steps: TimelineStep[] }) {
  return (
    <details className="rounded-lg border border-slate-200 bg-white">
      <summary className="cursor-pointer px-4 py-3 font-medium">{name} <span className="text-sm font-normal text-slate-500">· {steps.length} steps</span></summary>
      <ol className="divide-y divide-slate-100 border-t border-slate-100">
        {steps.map((s) => (
          <li key={s.step_id} className="flex gap-3 px-4 py-3 text-sm">
            <span className="w-6 shrink-0 text-slate-400">{s.step}</span>
            <div className="min-w-0 flex-1">
              <p>{s.intent ?? String(s.action.type)} <span className="text-slate-400">({String(s.action.type)})</span></p>
              <p className={s.outcome?.startsWith('ok') ? 'text-slate-500' : 'text-red-600'}>{s.outcome}</p>
              <p className="truncate text-xs text-slate-400">{s.url}</p>
            </div>
            <Shot url={s.screenshot_url} caption={`${name} step ${s.step}`} small />
          </li>
        ))}
      </ol>
    </details>
  )
}

function Coverage({ pages, steps, testers }: { pages: string[]; steps: number; testers: number }) {
  const count = pages.length === 1 ? '1 page' : `${pages.length} pages`
  return (
    <section>
      <h2 className="text-lg font-semibold">What was checked</h2>
      <p className="mt-1 max-w-[75ch] text-sm text-slate-500">
        {testers ? `${testers} ${testers === 1 ? 'tester' : 'testers'} took ${steps} steps over ${count}.`
          : `Code read ${count}. No tester tried the task.`} Pages not listed were not looked at, and no
        finding on a listed page does not mean it has no bugs.
      </p>
      {pages.length > 0 && (
        <details className="mt-2 text-sm">
          <summary className="w-fit cursor-pointer text-slate-500">Show the {count}</summary>
          <ul className="mt-2 flex flex-wrap gap-2">
            {pages.map((p) => <li key={p} className="rounded border border-slate-200 bg-white px-2 py-1"><code>{p}</code></li>)}
          </ul>
        </details>
      )}
    </section>
  )
}

export default function ReportView({ report }: { report: Report }) {
  const s = report.summary
  const [seriousOnly, setSeriousOnly] = useState(false)
  const serious = report.friction.filter((f) => f.severity >= 3)
  const shown = seriousOnly ? serious : report.friction
  const root = useReveal(`${report.test_run_id}:${seriousOnly}`)
  const quick = s.personas === 0 // a quick check: no testers, so nothing to say about them
  return (
    <div ref={root} className="space-y-6">
      <div className={`grid gap-4 tabular-nums ${quick ? 'sm:grid-cols-2' : 'grid-cols-2 lg:grid-cols-4'}`}>
        {[
          ['Completed the goal', quick ? 'not tried' : `${s.completed}/${s.personas}`],
          ['Friction points', String(s.friction_points)],
          ['Confirmed by code', String(report.friction.filter(proved).length)],
          ['Avg steps', quick ? '0' : String(s.avg_steps)],
        ].filter(([k]) => !quick || (k !== 'Completed the goal' && k !== 'Avg steps')).map(([k, v]) => (
          <Card key={k}><p className="text-sm text-slate-500">{k}</p><p className="font-display text-4xl font-semibold"><CountUp value={v} /></p>
            {k === 'Confirmed by code' && <p className="text-sm text-slate-500">and {report.friction.filter((f) => !proved(f)).length} to check yourself</p>}</Card>
        ))}
      </div>

      {quick ? (
        <Card>This was a quick check: code only, with no testers. It cannot tell whether a visitor can finish the task, and it misses bugs that testers find. Run testers for the full picture.</Card>
      ) : (
      <div>
        <h2 className="mb-2 text-lg font-semibold">Personas</h2>
        <div className="flex flex-wrap gap-2">
          {report.personas.map((p) => (
            <span key={p.name} className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm">
              {p.name} <OutcomeBadge outcome={p.outcome} /> <span className="text-slate-400">{p.steps} steps</span>
            </span>
          ))}
        </div>
        {report.personas.some((p) => p.stuck_note) && (
          <ul className="mt-3 space-y-1 text-sm text-slate-700">
            {report.personas.filter((p) => p.stuck_note).map((p) => (
              <li key={p.name}><b>{p.name}:</b> {p.stuck_note}</li>
            ))}
          </ul>
        )}
      </div>
      )}

      <div>
        {report.friction.length > 0 && (
          <div className="mb-4 flex flex-wrap items-center gap-2">
            {serious.length > 0 && serious.length < report.friction.length && (
              <div className="flex gap-2" role="group" aria-label="Which findings to show">
                {([[false, `All (${report.friction.length})`], [true, `Blockers and major (${serious.length})`]] as const).map(([only, name]) => (
                  <button key={name} type="button" aria-pressed={seriousOnly === only} onClick={() => setSeriousOnly(only)}
                    className={`rounded-full border px-3.5 py-1.5 text-sm transition ${seriousOnly === only
                      ? 'border-indigo-500 bg-indigo-50 text-indigo-700' : 'border-slate-200 text-slate-500 hover:text-slate-800'}`}>
                    {name}
                  </button>
                ))}
              </div>
            )}
            <span className="ml-auto"><CopyButton label="Copy whole report" text={() => reportMarkdown(report)} /></span>
          </div>
        )}
        {report.friction.length === 0 && <Card>No friction found. Either the site is clean, or the checks did not get far enough to see its problems.</Card>}
        {SHELVES.map(({ title, note, has }) => {
          const found = shown.filter(has)
          const heading = `${title} (${found.length})`
          const cards = (
            <div className={`grid items-start gap-3 ${found.length > 1 ? 'xl:grid-cols-2' : ''}`}>
              {found.map((f) => <FrictionCard key={f.id} f={f} total={s.personas} url={report.url} />)}
            </div>
          )
          // Unproved leads start closed, so proven findings are read first. With nothing proven they
          // stay open: a closed list would look like an empty report.
          if (title === LEADS && shown.some(SHELVES[0].has)) return found.length > 0 && (
            <details key={title} className="mb-6">
              <summary className="cursor-pointer text-lg font-semibold">{heading}</summary>
              <p className="mb-3 mt-1 text-sm text-slate-500">{note}</p>
              {cards}
            </details>
          )
          return found.length > 0 && (
            <section key={title} className="mb-6">
              <h2 className="text-lg font-semibold">{heading}</h2>
              <p className="mb-3 text-sm text-slate-500">{note}</p>
              {cards}
            </section>
          )
        })}
      </div>

      <Coverage pages={report.coverage.pages} steps={report.coverage.steps} testers={s.personas} />

      {!quick && <div>
        <h2 className="mb-3 text-lg font-semibold">Step-by-step timelines</h2>
        <div className="space-y-2">
          {Object.entries(report.timeline).map(([name, steps]) => <Timeline key={name} name={name} steps={steps} />)}
        </div>
      </div>}
    </div>
  )
}
