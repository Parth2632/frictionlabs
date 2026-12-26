import { useCallback, useEffect, useState } from 'react'
import { api, type Persona, type Project, type Traits } from '../api'
import { Button, Card, ErrorNote, Hint, Stepper, label } from '../components/ui'
import NotFound from '../components/NotFound'
import { useReveal } from '../motion'

const LEVELS = ['low', 'medium', 'high'] as const

function PersonaCard({ p, selected, onToggle, onSaved }: {
  p: Persona; selected: boolean; onToggle: () => void; onSaved: (p: Persona) => void
}) {
  const [editing, setEditing] = useState(false)
  const [traits, setTraits] = useState<Traits>(p.traits)
  const [error, setError] = useState<string | null>(null)
  const editable = p.project_id !== null

  async function save() {
    try {
      onSaved(await api.editPersona(p.id, p.name, traits))
      setEditing(false)
    } catch (e) {
      setError((e as Error).message)
    }
  }
  const t = p.traits
  return (
    <Card className={selected ? 'ring-2 ring-indigo-500' : ''}>
      <label className="flex cursor-pointer items-start gap-3">
        <input type="checkbox" checked={selected} onChange={onToggle} className="mt-1.5 h-4 w-4" />
        <div className="min-w-0 flex-1">
          <div className="flex items-baseline justify-between gap-2">
            <h3 className="font-semibold">{p.name}</h3>
            <span className="text-xs uppercase tracking-wide text-slate-400">{p.source}</span>
          </div>
          <p className="mt-1 text-sm text-slate-600">{t.background}</p>
          <div className="mt-2 flex flex-wrap gap-1.5 text-xs">
            {[`tech: ${t.tech_literacy}`, `patience: ${t.patience}/5`, label(t.reading_style),
              `access: ${label(t.accessibility_needs)}`, `language: ${t.language_comfort}`].map((x) => (
              <span key={x} className="rounded-full bg-slate-100 px-2 py-0.5 text-slate-700">{x}</span>
            ))}
          </div>
        </div>
      </label>
      {editable && !editing && (
        <button className="mt-2 text-xs text-indigo-600 hover:underline" onClick={() => setEditing(true)}>Edit traits</button>
      )}
      {editing && (
        <div className="mt-3 space-y-2 border-t border-slate-100 pt-3 text-sm">
          <label className="flex items-center justify-between">Tech literacy
            <select value={traits.tech_literacy} onChange={(e) => setTraits({ ...traits, tech_literacy: e.target.value as Traits['tech_literacy'] })}
              className="rounded border border-slate-300 px-2 py-1">
              {LEVELS.map((l) => <option key={l}>{l}</option>)}
            </select>
          </label>
          <label className="flex items-center justify-between">Patience ({traits.patience})
            <input type="range" min={1} max={5} value={traits.patience}
              onChange={(e) => setTraits({ ...traits, patience: Number(e.target.value) })} />
          </label>
          <label className="flex items-center justify-between">Accessibility
            <select value={traits.accessibility_needs} onChange={(e) => setTraits({ ...traits, accessibility_needs: e.target.value as Traits['accessibility_needs'] })}
              className="rounded border border-slate-300 px-2 py-1">
              <option value="none">none</option><option value="screen_reader">screen reader</option><option value="keyboard_only">keyboard only</option>
            </select>
          </label>
          <ErrorNote message={error} />
          <div className="flex gap-2">
            <Button onClick={save}>Save</Button>
            <Button variant="secondary" onClick={() => { setTraits(p.traits); setEditing(false) }}>Cancel</Button>
          </div>
        </div>
      )}
    </Card>
  )
}

export default function ProjectPage({ id, initialGoal }: { id: number; initialGoal: string }) {
  const [project, setProject] = useState<Project | null>(null)
  const [personas, setPersonas] = useState<Persona[]>([])
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [goal, setGoal] = useState(initialGoal)
  const [strategy, setStrategy] = useState('persona_rules')
  const [maxSteps, setMaxSteps] = useState(15)
  const [vision, setVision] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [missing, setMissing] = useState<string | null>(null)
  const [busy, setBusy] = useState<'generate' | 'run' | null>(null)

  const load = useCallback(async () => {
    try {
      try { setProject(await api.project(id)) } catch (e) { setMissing((e as Error).message); return }
      const list = await api.personas(id)
      setPersonas(list)
      // Start with a useful pair ticked (a newcomer and an explorer) so one click runs a test.
      const pair = list.filter((p) => /^(Priya|Dev) /.test(p.name)).map((p) => p.id)
      setSelected((s) => (s.size ? s : new Set(pair.length ? pair : list.slice(0, 2).map((p) => p.id))))
    } catch (e) {
      setError((e as Error).message)
    }
  }, [id])
  useEffect(() => { void load() }, [load])

  async function generate() {
    setBusy('generate'); setError(null)
    try {
      const made = await api.generate(id, 4)
      setPersonas((prev) => [...prev, ...made])
      setSelected(new Set(made.map((p) => p.id)))
    } catch (e) {
      setError((e as Error).message)
    } finally { setBusy(null) }
  }

  async function start() {
    setBusy('run'); setError(null)
    try {
      const run = await api.startRun({ project_id: id, goal, persona_ids: [...selected], strategy, max_steps: maxSteps, vision })
      window.location.hash = `#/runs/${run.id}`
    } catch (e) {
      setError((e as Error).message); setBusy(null)
    }
  }

  const root = useReveal(personas.length)
  const toggle = (pid: number) => setSelected((s) => {
    const next = new Set(s)
    if (next.has(pid)) next.delete(pid); else next.add(pid)
    return next
  })
  const ok = selected.size >= 1 && selected.size <= 5 && goal.trim().length >= 3

  if (missing) return <NotFound message={`This test could not be opened: ${missing}.`} />

  return (
    <div ref={root} className="space-y-6">
      <div>
        <a href="#/" className="text-sm text-indigo-600 hover:underline">← New test</a>
        <h1 className="mt-1 text-2xl font-bold">Choose who tests this site</h1>
        <p className="text-sm text-slate-500">{project?.base_url}</p>
        <p className="mt-2 text-sm text-slate-700"><b>Audience:</b> {project?.audience_description}</p>
      </div>

      <Stepper current={2} />
      <Hint>
        Two personas are already selected, so you can run the test as it is. A step limit of 6 is
        quicker for a first try. On a local model a run takes several minutes.
      </Hint>

      <Card className="space-y-3">
        <label className="block text-sm font-medium">Goal
          <input value={goal} onChange={(e) => setGoal(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" />
        </label>
        <label className="block text-sm font-medium">Max steps per persona
          <input type="number" min={3} max={25} value={maxSteps} onChange={(e) => setMaxSteps(Number(e.target.value))}
            className="ml-2 w-20 rounded border border-slate-300 px-2 py-1 text-sm font-normal" />
          <span className="ml-2 text-xs font-normal text-slate-500">How many clicks or entries each tester may make.</span>
        </label>
        <details className="space-y-3">
          <summary className="cursor-pointer text-sm font-medium text-slate-500">Advanced settings</summary>
        <label className="flex flex-wrap items-center gap-2 text-sm font-medium">
          <input type="checkbox" checked={vision} onChange={(e) => setVision(e.target.checked)} />
          Vision mode
          <span className="text-xs font-normal text-slate-500">personas also see screenshots, so they can spot low contrast, overlapping elements and fake buttons (uses a multimodal model; slower)</span>
        </label>
        <label className="block text-sm font-medium">Prompt strategy
          <select value={strategy} onChange={(e) => setStrategy(e.target.value)}
            className="ml-2 rounded border border-slate-300 px-2 py-1 text-sm font-normal">
            <option value="persona_rules">persona rules (default)</option>
            <option value="baseline">baseline (no persona behaviour rules)</option>
          </select>
        </label>
        </details>
      </Card>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">Pick 1–5 personas ({selected.size} selected)</h2>
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" onClick={generate} disabled={busy !== null}>
            {busy === 'generate' ? 'Generating…' : 'Generate personas for my audience'}
          </Button>
          <Button onClick={start} disabled={!ok || busy !== null}>{busy === 'run' ? 'Starting…' : 'Run test'}</Button>
        </div>
      </div>
      {!ok && (
        <p className="text-sm text-amber-600">
          {goal.trim().length < 3 ? 'Write a goal above to run the test.' : 'Tick between 1 and 5 testers to run the test.'}
        </p>
      )}
      <ErrorNote message={error} />
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {personas.map((p) => (
          <PersonaCard key={p.id} p={p} selected={selected.has(p.id)} onToggle={() => toggle(p.id)}
            onSaved={(u) => setPersonas((all) => all.map((x) => (x.id === u.id ? u : x)))} />
        ))}
      </div>
    </div>
  )
}
