import { useCallback, useEffect, useRef, useState } from 'react'
import { createTimeline, type Timeline } from 'animejs'
import { prefersReducedMotion } from '../motion'

type Move =
  | { do: 'type'; field: number; text: string }
  | { do: 'click' }
  | { do: 'error'; text: string }
  | { do: 'clear' }

// Three short stories of the kinds of bug the app looks for. They are illustrations, not real
// runs, and the page says so. The advice matches backend/app/analysis/fixes.py.
const STORIES = [
  {
    id: 'dead', tab: 'Dead button', site: 'ferries.example', who: 'Priya, first-time buyer',
    title: 'Hold a ferry ticket', fields: ['Your name', 'Adult, single'], button: 'Hold ticket',
    moves: [{ do: 'type', field: 0, text: 'Sam Test' }, { do: 'click' }, { do: 'click' }, { do: 'click' }] as Move[],
    kind: 'Dead end', what: '"Hold ticket" did nothing after 3 clicks.',
    fix: "Make the action respond, or say why it can't yet and what to do next.",
  },
  {
    id: 'lost', tab: 'Lost input', site: 'repairs.example', who: 'Dev, curious explorer',
    title: 'Ask for a repair', fields: ['Email', 'What is broken?'], button: 'Send request',
    moves: [{ do: 'type', field: 0, text: 'sam@example' }, { do: 'type', field: 1, text: 'Kettle will not heat' },
      { do: 'click' }, { do: 'error', text: 'Check your email address.' }, { do: 'clear' }] as Move[],
    kind: 'Data loss', what: 'The form emptied itself when it showed an error.',
    fix: 'Keep what the user typed when showing an error or going back.',
  },
  {
    id: 'vague', tab: 'Vague error', site: 'notes.example', who: 'Meera, not very technical',
    title: 'Create your account', fields: ['Email', 'Password'], button: 'Create account',
    moves: [{ do: 'type', field: 0, text: 'sam@example.com' }, { do: 'type', field: 1, text: '••••••' },
      { do: 'click' }, { do: 'error', text: 'Something went wrong.' }, { do: 'click' }] as Move[],
    kind: 'Vague error', what: '"Something went wrong" does not say what to change.',
    fix: 'Say which field is wrong and how to fix it, next to that field.',
  },
  {
    id: 'silent', tab: 'Silent save', site: 'club.example', who: 'Arun, in a hurry',
    title: 'Change your display name', fields: ['Display name', 'City'], button: 'Save changes',
    moves: [{ do: 'type', field: 0, text: 'Sam Test' }, { do: 'click' }, { do: 'click' }] as Move[],
    kind: 'No feedback', what: 'Nothing says whether the change was saved.',
    fix: 'Say what happened after the action, next to the button.',
  },
]

// What the persona is doing, shown under the window as the story plays.
const says = (m: Move, story: { fields: string[]; button: string }) =>
  m.do === 'type' ? `Types into "${story.fields[m.field]}"`
    : m.do === 'click' ? `Clicks "${story.button}"`
      : m.do === 'error' ? `Reads "${m.text}"`
        : 'Watches the form empty itself'

export default function StuckReplay() {
  const [index, setIndex] = useState(0)
  const [play, setPlay] = useState(0)
  const yourTurn = index === STORIES.length
  const story = STORIES[Math.min(index, STORIES.length - 1)]
  return (
    <div>
      <div className="mb-3 flex flex-wrap gap-2" role="group" aria-label="Choose an example bug">
        {STORIES.map((s, i) => (
          <button key={s.id} type="button" aria-pressed={i === index}
            onClick={() => { setIndex(i); setPlay((p) => p + 1) }}
            className={`rounded-full border px-3.5 py-1.5 text-sm transition ${i === index
              ? 'border-indigo-500 bg-indigo-50 text-indigo-700' : 'border-slate-200 text-slate-500 hover:text-slate-800'}`}>
            {s.tab}
          </button>
        ))}
        <button type="button" aria-pressed={yourTurn} onClick={() => setIndex(STORIES.length)}
          className={`rounded-full border px-3.5 py-1.5 text-sm transition ${yourTurn
            ? 'border-indigo-500 bg-indigo-50 text-indigo-700' : 'border-orange-800/50 text-orange-800'}`}>
          Try it yourself
        </button>
      </div>
      {yourTurn ? <YourTurn /> : (
        <>
          <Stage key={`${story.id}-${play}`} story={story} />
          <div className="mt-2 flex justify-end text-xs">
            <button type="button" onClick={() => setPlay((p) => p + 1)} className="text-indigo-600 hover:underline">Replay</button>
          </div>
        </>
      )}
      <p className="mt-1 text-xs text-slate-500">An illustration, not a live run</p>
    </div>
  )
}

function Stage({ story }: { story: (typeof STORIES)[number] }) {
  const stage = useRef<HTMLDivElement>(null)
  const cursor = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLSpanElement>(null)
  const ring = useRef<HTMLDivElement>(null)
  const error = useRef<HTMLParagraphElement>(null)
  const finding = useRef<HTMLDivElement>(null)
  const caption = useRef<HTMLParagraphElement>(null)
  const fields = useRef<(HTMLDivElement | null)[]>([])

  const write = useCallback((i: number, text: string) => {
    const field = fields.current[i]
    if (!field) return
    field.textContent = text || story.fields[i]
    field.dataset.filled = String(Boolean(text))
  }, [story])

  useEffect(() => {
    const box = stage.current!
    // Where an element is inside the stage, so the pretend cursor can be sent to it.
    const at = (el: HTMLElement) => {
      const a = el.getBoundingClientRect()
      const b = box.getBoundingClientRect()
      return { x: a.left - b.left + Math.min(a.width / 2, 80), y: a.top - b.top + a.height / 2 }
    }
    if (prefersReducedMotion()) {
      // No movement: show how the story ends.
      for (const m of story.moves) {
        if (m.do === 'type') write(m.field, m.text)
        if (m.do === 'error') error.current!.textContent = m.text
        if (m.do === 'clear') story.fields.forEach((_, i) => write(i, ''))
      }
      cursor.current!.style.display = 'none'
      finding.current!.style.opacity = '1'
      return
    }
    let timeline: Timeline | undefined
    const start = () => {
      const target = at(button.current!)
      ring.current!.style.left = `${target.x}px`
      ring.current!.style.top = `${target.y}px`
      timeline = createTimeline({ defaults: { ease: 'out(3)' } })
      let first = true
      let last = ''
      const moveTo = (el: HTMLElement, key: string) => {
        if (key === last) return
        last = key
        const p = at(el)
        timeline!.add(cursor.current!, {
          translateX: first ? [box.clientWidth - 60, p.x] : p.x,
          translateY: first ? [box.clientHeight - 80, p.y] : p.y,
          duration: 620,
        }, first ? 250 : '+=120')
        first = false
      }
      for (const m of story.moves) {
        timeline.call(() => { caption.current!.textContent = says(m, story) }, '+=0')
        if (m.do === 'type') {
          moveTo(fields.current[m.field]!, `field${m.field}`)
          const typed = { n: 0 }
          timeline.add(typed, {
            n: m.text.length, duration: Math.max(350, m.text.length * 45), ease: 'linear',
            onUpdate: () => write(m.field, m.text.slice(0, Math.round(typed.n))),
          }, '+=80')
        } else if (m.do === 'click') {
          moveTo(button.current!, 'button')
          timeline.add(button.current!, { scale: [1, 0.93, 1], duration: 200 }, '+=300')
            .add(ring.current!, { opacity: [0.9, 0], scale: [0.3, 1.6], duration: 480 }, '<<')
        } else if (m.do === 'error') {
          timeline.call(() => { error.current!.textContent = m.text }, '+=150')
            .add(error.current!, { translateX: [-8, 8, -5, 5, 0], duration: 360 })
        } else {
          timeline.call(() => story.fields.forEach((_, i) => write(i, '')), '+=350')
        }
      }
      timeline.add(finding.current!, { opacity: [0, 1], translateY: [26, 0], duration: 420 }, '+=450')
    }
    // Wait until the story is actually on screen, or it can be over before anyone scrolls to it.
    let cancelled = false
    const seen = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return
      seen.disconnect()
      document.fonts.ready.then(() => { if (!cancelled) start() })
    }, { threshold: 0.5 })
    seen.observe(box)
    return () => { cancelled = true; seen.disconnect(); timeline?.revert() }
  }, [story, write])

  return (
    <div ref={stage} role="img"
      aria-label={`Example on a pretend website. ${story.what} FrictionLabs reports it as ${story.kind}. Suggested fix: ${story.fix}`}
      className="relative h-[490px] overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl shadow-black/60 sm:h-[460px]">
      <div className="flex items-center gap-1.5 border-b border-slate-200 px-3.5 py-3 text-xs text-slate-500">
        {[0, 1, 2].map((i) => <i key={i} className="h-2.5 w-2.5 rounded-full bg-slate-200" />)}
        <span className="ml-2">{story.site}</span>
        <span className="ml-auto">{story.who}</span>
      </div>
      <div className="px-6 py-5">
        <p className="mb-3 text-lg font-semibold">{story.title}</p>
        {story.fields.map((name, i) => (
          <div key={name} ref={(el) => { fields.current[i] = el }}
            className="mb-2.5 h-11 truncate rounded-lg border border-slate-200 px-3 py-2.5 text-sm text-slate-400 data-[filled=true]:text-slate-800">
            {name}
          </div>
        ))}
        <span ref={button} className="inline-block rounded-lg bg-slate-800 px-5 py-2.5 text-sm font-semibold text-slate-50">
          {story.button}
        </span>
        <p ref={error} className="mt-2 h-5 text-sm text-red-600" />
        <p ref={caption} className="mt-1 h-5 text-xs text-slate-500" />
      </div>
      <div ref={ring} className="pointer-events-none absolute -ml-6 -mt-6 h-12 w-12 rounded-full border-2 border-orange-800 opacity-0" />
      <div ref={cursor} className="pointer-events-none absolute left-0 top-0 h-6 w-6">
        <svg viewBox="0 0 24 24" fill="#fff" stroke="#000"><path d="M4 2l16 9-7 2-3 7z" /></svg>
      </div>
      <div ref={finding} className="absolute inset-x-4 bottom-4 rounded-xl border border-orange-800/40 bg-orange-100 px-4 py-3 text-sm opacity-0">
        <p className="font-semibold text-orange-800">Major · {story.kind}</p>
        <p className="text-slate-700">{story.what}</p>
        <p className="mt-1 text-slate-500">Suggested fix: {story.fix}</p>
      </div>
    </div>
  )
}

/** The same kind of broken button, for the visitor to press. */
function YourTurn() {
  const [clicks, setClicks] = useState(0)
  return (
    <div className="h-[490px] overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl shadow-black/60 sm:h-[460px]">
      <div className="flex items-center gap-1.5 border-b border-slate-200 px-3.5 py-3 text-xs text-slate-500">
        {[0, 1, 2].map((i) => <i key={i} className="h-2.5 w-2.5 rounded-full bg-slate-200" />)}
        <span className="ml-2">ferries.example</span>
        <span className="ml-auto">You</span>
      </div>
      <div className="px-6 py-5">
        <p className="mb-3 text-lg font-semibold">Hold a ferry ticket</p>
        <input aria-label="Your name" placeholder="Your name" autoComplete="off"
          className="mb-3 block h-11 w-full rounded-lg border border-slate-200 bg-slate-50 px-3 text-sm outline-none focus:border-indigo-500" />
        <button type="button" data-dead onClick={() => setClicks((c) => c + 1)}
          className="rounded-lg bg-slate-800 px-5 py-2.5 text-sm font-semibold text-slate-50 active:scale-95">
          Hold ticket
        </button>
        <div aria-live="polite">
          {clicks > 0 && clicks < 3 && <p className="mt-3 text-sm text-slate-500">Nothing happened. Try again?</p>}
          {clicks >= 3 && (
            <div className="mt-4 rounded-xl border border-orange-800/40 bg-orange-100 px-4 py-3 text-sm">
              <p className="font-semibold text-orange-800">Major · Dead end</p>
              <p className="text-slate-700">You clicked "Hold ticket" {clicks} times. Nothing happened.</p>
              <p className="mt-1 text-slate-500">Suggested fix: {STORIES[0].fix}</p>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
