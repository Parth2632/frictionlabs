import { useEffect, useRef, useState } from 'react'
import { animate } from 'animejs'
import { prefersReducedMotion } from '../motion'

const NAME = 'Sam Test'
// The advice matches backend/app/analysis/fixes.py.
const FIX = "Make the action respond, or say why it can't yet and what to do next."

const STEPS = [
  ['Meet Priya.', 'A first-time buyer with one job: hold a ferry ticket. She is one of the personas who try your site for you.'],
  ['She fills in the form.', 'She types like a visitor would, in a real browser, on your real page.'],
  ['The button does nothing.', 'She clicks. Waits. Clicks again. Nothing on the page tells her why.'],
  ['You get the proof.', 'Code checks what actually happened and reports it, with the steps behind it.'],
  ['Your turn.', 'The button in the picture is broken on purpose. Try to hold a ticket yourself.'],
] as const

/** A five-step story told by ordinary scrolling: the words move, the picture stays put and
    changes. Nothing takes over the mouse wheel. */
export default function Story({ onSkip }: { onSkip: () => void }) {
  const [step, setStep] = useState(0)
  const steps = useRef<(HTMLLIElement | null)[]>([])

  useEffect(() => {
    // The step crossing a line across the screen is the current one. On narrow screens the
    // picture covers the top, so the line sits lower.
    const wide = window.matchMedia('(min-width: 1024px)').matches
    const seen = new IntersectionObserver((entries) => {
      for (const e of entries) if (e.isIntersecting) setStep(Number((e.target as HTMLElement).dataset.step))
    }, { rootMargin: wide ? '-50% 0px -50% 0px' : '-78% 0px -22% 0px' })
    steps.current.forEach((el) => el && seen.observe(el))
    return () => seen.disconnect()
  }, [])

  return (
    <section aria-label="How a bug is found" className="lg:grid lg:grid-cols-[1fr_1.05fr] lg:gap-16">
      <div className="sticky top-16 z-[5] bg-slate-50 pb-3 pt-2 lg:order-2 lg:top-24 lg:self-start lg:bg-transparent">
        <Picture step={step} />
      </div>
      <ol>
        {STEPS.map(([title, text], i) => (
          <li key={title} data-step={i} ref={(el) => { steps.current[i] = el }}
            className={`flex min-h-[62vh] flex-col justify-center transition-opacity duration-300 lg:min-h-[78vh] ${i === step ? '' : 'opacity-35'}`}>
            <h2 className="font-display text-4xl font-semibold leading-tight sm:text-5xl">{title}</h2>
            <p className="mt-4 max-w-md text-lg text-slate-500">{text}</p>
            {i === 4 && (
              <button type="button" onClick={onSkip} className="mt-5 self-start text-indigo-600 hover:underline">
                Skip to testing your own site ↓
              </button>
            )}
          </li>
        ))}
      </ol>
    </section>
  )
}

function Picture({ step }: { step: number }) {
  const yourTurn = step === 4
  const [typed, setTyped] = useState('')
  const [name, setName] = useState('')
  const [clicks, setClicks] = useState<number[]>([])
  const ring = useRef<HTMLSpanElement>(null)

  // Priya's typing, once her step is reached.
  useEffect(() => {
    if (step === 0) { setTyped(''); return }
    if (step !== 1 || prefersReducedMotion()) { setTyped(NAME); return }
    const count = { n: 0 }
    const run = animate(count, {
      n: NAME.length, duration: 700, ease: 'linear',
      onUpdate: () => setTyped(NAME.slice(0, Math.round(count.n))),
    })
    return () => { run.cancel() }
  }, [step])

  // Her three clicks.
  useEffect(() => {
    if (step !== 2 || prefersReducedMotion()) return
    const run = animate(ring.current!, { opacity: [0.9, 0], scale: [0.3, 1.8], duration: 600, loop: 2, loopDelay: 250 })
    return () => { run.revert() }
  }, [step])

  const seconds = clicks.length > 1 ? Math.max(1, Math.round((clicks[clicks.length - 1] - clicks[0]) / 1000)) : 0
  const stuck = yourTurn && clicks.length >= 3
  const report = step === 3 || stuck

  function press() {
    setClicks((c) => [...c, Date.now()])
    if (!prefersReducedMotion()) animate(ring.current!, { opacity: [0.9, 0], scale: [0.3, 1.8], duration: 500 })
  }

  return (
    <div className="h-[392px] overflow-hidden rounded-2xl border border-slate-200 bg-white sm:h-[420px] lg:h-[470px]">
      <div className="flex items-center gap-1.5 border-b border-slate-200 px-4 py-3 text-xs text-slate-500">
        {[0, 1, 2].map((i) => <i key={i} className="h-2.5 w-2.5 rounded-full bg-slate-200" />)}
        <span className="ml-2">ferries.example</span>
        <span className="ml-auto">{yourTurn ? 'You' : 'Priya, first-time buyer'}</span>
      </div>
      <div className="px-5 py-4 sm:px-7 sm:py-5">
        <p className="mb-3 text-lg font-semibold">Hold a ferry ticket</p>
        <label className="block text-xs text-slate-500"><span className="sr-only sm:not-sr-only">Your name</span>
          <input value={yourTurn ? name : typed} onChange={(e) => setName(e.target.value)} readOnly={!yourTurn}
            tabIndex={yourTurn ? 0 : -1} placeholder="Your name" autoComplete="off"
            className="mb-3 mt-1 block h-11 w-full rounded-lg border border-slate-200 bg-slate-50 px-3 text-sm text-slate-800 outline-none focus:border-indigo-500" />
        </label>
        <span className="relative inline-block">
          <button type="button" onClick={yourTurn ? press : undefined} tabIndex={yourTurn ? 0 : -1}
            aria-disabled={!yourTurn} className="rounded-lg bg-slate-800 px-5 py-2.5 text-sm font-semibold text-slate-50 active:scale-95">
            Hold ticket
          </button>
          <span ref={ring} aria-hidden="true"
            className="pointer-events-none absolute left-1/2 top-1/2 -ml-6 -mt-6 h-12 w-12 rounded-full border-2 border-orange-800 opacity-0" />
        </span>
        <div aria-live="polite">
          {yourTurn && !stuck && clicks.length > 0 && (
            <p className="mt-3 text-sm text-slate-500">Nothing happened. Try again?</p>
          )}
          {report && <Finding key={stuck ? 'you' : 'priya'} what={stuck
            ? `You clicked "Hold ticket" ${clicks.length} times in ${seconds} second${seconds === 1 ? '' : 's'}. Nothing happened.`
            : '"Hold ticket" did nothing after 3 clicks.'} />}
        </div>
        {stuck && (
          <button type="button" onClick={() => { setClicks([]); setName('') }} className="mt-2 text-xs text-indigo-600 hover:underline">
            Start over
          </button>
        )}
      </div>
    </div>
  )
}

function Finding({ what }: { what: string }) {
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (prefersReducedMotion()) return
    const run = animate(box.current!, { opacity: [0, 1], translateY: [24, 0], duration: 420, ease: 'out(3)' })
    return () => { run.revert() }
  }, [])
  return (
    <div ref={box} className="mt-3 rounded-xl border border-orange-800/40 bg-orange-100 px-4 py-3 text-sm sm:mt-4">
      <p className="font-semibold text-orange-800">Major · Dead end</p>
      <p className="text-slate-700">{what}</p>
      <p className="mt-1 text-slate-500">Suggested fix: {FIX}</p>
    </div>
  )
}
