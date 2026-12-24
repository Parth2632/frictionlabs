import type { ReactNode } from 'react'

export function Card({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <div className={`rounded-xl border border-slate-200 bg-white p-5 shadow-sm ${className}`}>{children}</div>
}

export function Button({
  children, onClick, disabled, variant = 'primary', type = 'button',
}: {
  children: ReactNode; onClick?: () => void; disabled?: boolean
  variant?: 'primary' | 'secondary'; type?: 'button' | 'submit'
}) {
  const style = variant === 'primary'
    ? 'bg-indigo-600 text-[#fff] hover:bg-indigo-700 disabled:bg-indigo-300 disabled:text-slate-400'
    : 'border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 disabled:text-slate-400'
  return (
    <button type={type} onClick={onClick} disabled={disabled}
      className={`rounded-lg px-4 py-2 text-sm font-medium transition ${style}`}>
      {children}
    </button>
  )
}

export function ErrorNote({ message }: { message: string | null }) {
  if (!message) return null
  return <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{message}</p>
}

const SEVERITY: Record<number, { label: string; cls: string }> = {
  4: { label: 'Blocker', cls: 'bg-red-100 text-red-800' },
  3: { label: 'Major', cls: 'bg-orange-100 text-orange-800' },
  2: { label: 'Minor', cls: 'bg-amber-100 text-amber-800' },
  1: { label: 'Cosmetic', cls: 'bg-slate-100 text-slate-700' },
}
export function SeverityBadge({ level }: { level: number }) {
  const s = SEVERITY[level] ?? SEVERITY[1]
  return <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${s.cls}`}>{s.label}</span>
}

const OUTCOME: Record<string, string> = {
  completed: 'bg-emerald-100 text-emerald-800',
  gave_up: 'bg-red-100 text-red-800',
  blocked: 'bg-purple-100 text-purple-800',
  budget_exceeded: 'bg-amber-100 text-amber-800',
}
export function OutcomeBadge({ outcome }: { outcome: string | null }) {
  if (!outcome) return <span className="rounded-full bg-sky-100 px-2.5 py-0.5 text-xs font-semibold text-sky-800">running</span>
  return (
    <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${OUTCOME[outcome] ?? 'bg-slate-100'}`}>
      {outcome === 'budget_exceeded' ? 'ran out of steps' : outcome.replace('_', ' ')}
    </span>
  )
}

const STAGES = ['Describe your test', 'Pick your testers', 'Watch and read the report']

/** Where the user is in the three-step flow. */
export function Stepper({ current }: { current: 1 | 2 | 3 }) {
  return (
    <ol className="flex flex-wrap items-center gap-x-3 gap-y-2 text-sm" aria-label="Progress">
      {STAGES.map((name, i) => {
        const n = i + 1
        const active = n === current
        return (
          <li key={name} className="flex items-center gap-2" aria-current={active ? 'step' : undefined}>
            {i > 0 && <span className="hidden h-px w-8 bg-slate-300 sm:block" />}
            <span className={`flex h-6 w-6 items-center justify-center rounded-full text-xs font-bold ${
              active ? 'bg-indigo-600 text-[#fff]' : n < current ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-100 text-slate-500'}`}>
              {n < current ? '✓' : n}
            </span>
            <span className={active ? 'font-semibold' : 'text-slate-500'}>{name}</span>
          </li>
        )
      })}
    </ol>
  )
}

/** A short "what to do here" note. */
export function Hint({ children }: { children: ReactNode }) {
  return (
    <p className="flex gap-3 rounded-xl border border-indigo-300 bg-indigo-50 px-4 py-3 text-sm text-slate-700">
      <span aria-hidden>💡</span><span>{children}</span>
    </p>
  )
}

export const label = (s: string) => s.replace(/_/g, ' ')
