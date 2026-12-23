import { useEffect, useState } from 'react'
import { api } from '../api'
import { Card } from './ui'

type Row = Record<string, number | string | null>
const pct = (v: number | string | null) => (typeof v === 'number' ? `${Math.round(v * 100)}%` : 'n/a')

// Real numbers from the evaluation harness (eval/results.md), not marketing copy: the section
// stays empty until `make eval` has produced results.
export default function EvalSection() {
  const [rows, setRows] = useState<Row[]>([])
  useEffect(() => { api.evalResults().then(setRows).catch(() => {}) }, [])
  const planted = rows.filter((r) => r.suite === 'planted')
  const real = rows.filter((r) => r.suite === 'real')
  const bestReal = [...real].sort((a, b) => Number(b.completion_rate) - Number(a.completion_rate))[0]
  if (planted.length === 0 && real.length === 0) return null

  // Only runs that also covered the clean control site can headline: without it a row has no
  // false-alarm figure and usually covers part of the suite. F1 stops noisy runs from winning.
  const f1 = (r: Row) => {
    const [p, q] = [Number(r.precision), Number(r.recall)]
    return p + q > 0 ? (2 * p * q) / (p + q) : 0
  }
  const best = planted.filter((r) => r.fp_rate !== null)
    .reduce<Row | null>((a, r) => (!a || f1(r) > f1(a) ? r : a), null)

  return (
    <div>
      <h2 className="mb-1 text-lg font-semibold">How well does it work?</h2>
      <p className="mb-3 text-sm text-slate-600">
        Measured against sites with known, planted usability bugs and against real public sites. Full
        method and every run are in <code>eval/results.md</code>.
      </p>
      <div className="grid gap-4 sm:grid-cols-3">
        {best && (
          <Card>
            <p className="text-sm text-slate-500">Planted bugs found (best full run)</p>
            <p className="text-3xl font-bold">{pct(best.recall)}</p>
            <p className="text-xs text-slate-500">precision {pct(best.precision)} · {String(best.model)}</p>
          </Card>
        )}
        {best && (
          <Card>
            <p className="text-sm text-slate-500">False alarms on a clean site</p>
            <p className="text-3xl font-bold">{String(best.fp_rate ?? 'n/a')}</p>
            <p className="text-xs text-slate-500">findings per run on the control site</p>
          </Card>
        )}
        {real.length > 0 && (
          <Card>
            <p className="text-sm text-slate-500">Real-site tasks completed</p>
            <p className="text-3xl font-bold">{pct(bestReal.completion_rate)}</p>
            <p className="text-xs text-slate-500">{String(bestReal.model)} · cost $0 on the free tier</p>
          </Card>
        )}
      </div>
    </div>
  )
}
