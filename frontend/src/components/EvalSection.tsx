import { useEffect, useState } from 'react'
import { api } from '../api'
import { Card } from './ui'

type Row = Record<string, number | string | null>
const MODEL = 'ollama:qwen2.5:7b-instruct'
const pct = (v: number | string | null) => (typeof v === 'number' ? `${Math.round(v * 100)}%` : 'n/a')

// Real numbers from the evaluation harness (eval/results.md), not marketing copy: the section
// stays empty until `make eval` has produced results.
export default function EvalSection() {
  const [rows, setRows] = useState<Row[]>([])
  useEffect(() => { api.evalResults().then(setRows).catch(() => {}) }, [])
  // One model only: the current default. Other rows in the results were measured before a prompt
  // fix and are inflated, so picking the "best" row would advertise the wrong number.
  const current = rows.filter((r) => r.model === MODEL && r.strategy === 'persona_rules')
  const planted = current.find((r) => r.suite === 'planted')
  const real = current.find((r) => r.suite === 'real')
  if (!planted) return null

  return (
    <div>
      <h2 className="mb-1 text-lg font-semibold">How well does it work?</h2>
      <p className="mb-3 text-sm text-slate-600">
        Measured with a small local model on demo sites with planted bugs. Expect worse on sites it has
        not seen. Method and limits are in <code>eval/results.md</code>.
      </p>
      <div className="grid gap-4 sm:grid-cols-3">
        <Card>
          <p className="text-sm text-slate-500">Planted bugs found</p>
          <p className="font-display text-4xl font-semibold">{pct(planted.recall)}</p>
          <p className="text-xs text-slate-500">{pct(planted.precision)} of findings were correct</p>
        </Card>
        <Card>
          <p className="text-sm text-slate-500">False alarms on a clean site</p>
          <p className="text-3xl font-bold">{String(planted.fp_rate ?? 'n/a')}</p>
          <p className="text-xs text-slate-500">findings per run on the control site</p>
        </Card>
        {real && (
          <Card>
            <p className="text-sm text-slate-500">Real sites: ended on the right page</p>
            <p className="text-3xl font-bold">{pct(real.completion_rate)}</p>
            <p className="text-xs text-slate-500">checked by code, one tester per site</p>
          </Card>
        )}
      </div>
    </div>
  )
}
