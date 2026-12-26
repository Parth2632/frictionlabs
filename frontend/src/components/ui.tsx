import PixelBug from './PixelBug'
import type { ReactNode } from 'react'

export function Card({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <div className={`rounded-2xl border border-slate-200 bg-white p-5 ${className}`} data-reveal>{children}</div>
}

export function Button({
  children, onClick, disabled, variant = 'primary', type = 'button',
}: {
  children: ReactNode; onClick?: () => void; disabled?: boolean
  variant?: 'primary' | 'secondary'; type?: 'button' | 'submit'
}) {
  const style = variant === 'primary'
    ? 'bg-crimson-700 text-slate-900 hover:bg-crimson-800 disabled:bg-slate-100 disabled:text-slate-400'
    : 'border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 disabled:text-slate-400'
  return (
    <button type={type} onClick={onClick} disabled={disabled}
      className={`rounded-full px-6 py-3 text-sm font-semibold transition duration-150 active:scale-[0.97] disabled:active:scale-100 ${style}`}>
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

const STAGES = ['Describe', 'Choose personas', 'Run and report']

/** Where the user is in the three-step flow. */
export function Stepper({ current }: { current: 1 | 2 | 3 }) {
  return (
    <ol className="flex flex-wrap gap-x-6 gap-y-1 border-b border-slate-200 text-sm" aria-label="Progress">
      {STAGES.map((name, i) => (
        <li key={name} aria-current={i + 1 === current ? 'step' : undefined}
          className={`-mb-px border-b-2 pb-2 ${i + 1 === current ? 'border-indigo-500 font-medium' : 'border-transparent text-slate-400'}`}>
          {i + 1}. {name}
        </li>
      ))}
    </ol>
  )
}

/** A short "what to do here" note. */
export function Hint({ children }: { children: ReactNode }) {
  return (
    <div className="flex max-w-2xl items-start gap-3">
      <span className="mt-0.5 shrink-0" title="Pip says"><PixelBug width={28} /></span>
      <p className="rounded-xl rounded-tl-none border border-slate-200 bg-white px-3.5 py-2 text-sm text-slate-600">{children}</p>
    </div>
  )
}

export const label = (s: string) => s.replace(/_/g, ' ')
