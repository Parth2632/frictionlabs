import { useEffect, useRef, useState } from 'react'
import { animate } from 'animejs'
import { GRAVITY, atRest, step, type Body } from '../physics'
import { prefersReducedMotion } from '../motion'
import PixelBug from './PixelBug'

const WIDTH = 80
const HEIGHT = 70
const MOON = 420

// Pip's answers. They are fixed text, so he never makes anything up.
const HELP = [
  { ask: 'How do I start?', say: 'Give me a web address, one task and who your visitors are. Or borrow a demo.', act: 'Fill in a demo', to: 'demo' },
  { ask: 'What can you find?', say: 'Things that stop a visitor: dead buttons, lost typing, vague errors and silent saves.', act: 'Show me', to: 'examples' },
  { ask: 'Is it safe to run?', say: 'Test only sites you own or may test. Runs use fake data and stop at card forms, logins and CAPTCHAs.', act: 'Test my site', to: 'form' },
] as const
export type PipTarget = (typeof HELP)[number]['to']

const chip = (on: boolean) => `rounded-full border px-3.5 py-1.5 transition disabled:opacity-40 ${on
  ? 'border-indigo-500 bg-indigo-50 text-indigo-700' : 'border-slate-200 text-slate-500 hover:border-indigo-300 hover:text-slate-800'}`

/** Pip can be picked up, thrown and poked. It only moves when the visitor makes it, then walks
    a little way back and stops, so nothing on the page moves for ever. */
export default function Pip({ onGo }: { onGo: (to: PipTarget) => void }) {
  const arena = useRef<HTMLDivElement>(null)
  const bug = useRef<HTMLButtonElement>(null)
  const art = useRef<HTMLSpanElement>(null)
  const body = useRef<Body>({ x: 0, y: 0, vx: 0, vy: 0, angle: 0, squash: 0, squashSpeed: 0 })
  const frame = useRef(0)
  const grip = useRef<{ dx: number; dy: number; moved: number; trail: [number, number, number][] } | null>(null)
  const dragged = useRef(false)
  const pokes = useRef<number[]>([])
  const [line, setLine] = useState('I’m Pip. Pick me up and throw me.')
  const [pose, setPose] = useState(0)
  const [help, setHelp] = useState<(typeof HELP)[number] | null>(null)
  const [moon, setMoon] = useState(false)
  const [leaf, setLeaf] = useState<number | null>(null)
  const [snacks, setSnacks] = useState(0)
  const [keepUp, setKeepUp] = useState({ now: 0, best: 0 })
  const gravity = useRef(GRAVITY)
  const food = useRef<number | null>(null) // where the leaf is, if there is one
  const airborne = useRef(false) // was it off the floor when last grabbed

  const say = (text: string) => { setHelp(null); setLine(text) }

  function eat() {
    food.current = null
    setLeaf(null)
    setSnacks((n) => n + 1)
    say('Nom. Crunchy.')
  }

  function dropLeaf() {
    const limits = box()
    // Somewhere far enough from him to be worth the walk.
    const far = body.current.x > limits.right / 2 ? 0 : limits.right / 2
    const x = far + Math.random() * (limits.right / 2)
    if (prefersReducedMotion()) { eat(); return }
    food.current = x
    setLeaf(x)
    say('A leaf! Coming.')
    run()
  }

  function toggleMoon() {
    gravity.current = moon ? GRAVITY : MOON
    setMoon(!moon)
    say(moon ? 'Back to Earth.' : 'Moon gravity. Throw me now.')
  }

  const box = () => ({ right: arena.current!.clientWidth - WIDTH, floor: arena.current!.clientHeight - HEIGHT })

  function draw() {
    const b = body.current
    bug.current!.style.transform = `translate(${b.x}px, ${b.y}px)`
    art.current!.style.transform = `rotate(${b.angle}deg) scale(${1 + b.squash}, ${1 - b.squash})`
  }

  // Runs only while something is moving.
  function run() {
    cancelAnimationFrame(frame.current)
    let last = performance.now()
    let walked = 0
    let walking = false
    const tick = (now: number) => {
      const dt = Math.min(0.1, (now - last) / 1000)
      last = now
      const b = body.current
      const limits = box()
      if (!walking) {
        // Small fixed slices, so a slow frame does not put it into slow motion.
        let hit = 0
        for (let left = dt; left > 0; left -= 1 / 120) hit = Math.max(hit, step(b, limits, Math.min(left, 1 / 120), gravity.current))
        if (hit > 700) dust(b.x + WIDTH / 2, b.y + HEIGHT)
        if (hit > 1300) say('Oof. That one is going in the report.')
        if (b.y >= limits.floor) setKeepUp((k) => (k.now ? { ...k, now: 0 } : k))
        if (atRest(b, limits)) {
          b.angle = b.squash = b.squashSpeed = 0
          walking = food.current !== null || Math.abs(b.x - limits.right / 2) > 90
          if (!walking) { draw(); return }
        }
      } else {
        const goal = food.current ?? limits.right / 2
        const way = Math.sign(goal - b.x)
        const stride = Math.min(Math.abs(goal - b.x), (food.current === null ? 90 : 220) * dt)
        b.x += way * stride
        walked += stride
        setPose(Math.floor(walked / 9) % 2)
        const there = Math.abs(b.x - goal) < 2
        if (there && food.current !== null) eat()
        if (there || (food.current === null && walked > 140)) { setPose(0); draw(); return }
      }
      draw()
      frame.current = requestAnimationFrame(tick)
    }
    frame.current = requestAnimationFrame(tick)
  }

  function dust(x: number, y: number) {
    for (let i = 0; i < 10; i++) {
      const bit = document.createElement('i')
      bit.className = 'pointer-events-none absolute h-1.5 w-1.5 bg-slate-500'
      bit.style.left = `${x}px`
      bit.style.top = `${y - 6}px`
      arena.current!.append(bit)
      animate(bit, {
        translateX: [0, (i - 4.5) * 14], translateY: [0, -8 - Math.random() * 26], opacity: [0.9, 0],
        duration: 420, ease: 'out(3)', onComplete: () => bit.remove(),
      })
    }
  }

  useEffect(() => {
    const place = () => {
      const limits = box()
      body.current.x = Math.min(body.current.x || limits.right / 2, limits.right)
      body.current.y = limits.floor
      draw()
    }
    place()
    window.addEventListener('resize', place)
    return () => { window.removeEventListener('resize', place); cancelAnimationFrame(frame.current) }
  }, [])

  function grab(e: React.PointerEvent) {
    cancelAnimationFrame(frame.current)
    e.currentTarget.setPointerCapture(e.pointerId)
    const a = arena.current!.getBoundingClientRect()
    const b = body.current
    grip.current = { dx: e.clientX - a.left - b.x, dy: e.clientY - a.top - b.y, moved: 0, trail: [] }
    dragged.current = false
    airborne.current = b.y < box().floor - 12
    setPose(1)
  }

  function drag(e: React.PointerEvent) {
    const held = grip.current
    if (!held) return
    const a = arena.current!.getBoundingClientRect()
    const limits = box()
    const b = body.current
    const x = Math.max(0, Math.min(limits.right, e.clientX - a.left - held.dx))
    const y = Math.max(0, Math.min(limits.floor, e.clientY - a.top - held.dy))
    held.moved += Math.abs(x - b.x) + Math.abs(y - b.y)
    b.angle = Math.max(-25, Math.min(25, (x - b.x) * 2)) // it swings as it is carried
    b.x = x
    b.y = y
    held.trail = [...held.trail.slice(-4), [x, y, e.timeStamp]]
    draw()
  }

  function release(e: React.PointerEvent) {
    const held = grip.current
    if (!held) return
    grip.current = null
    setPose(0)
    dragged.current = held.moved > 6
    const b = body.current
    if (prefersReducedMotion()) {
      // No flying about: it is simply set down where it was let go.
      b.y = box().floor
      b.angle = 0
      draw()
      return
    }
    // Throw speed is the movement over the last few moments of the drag.
    const first = held.trail.find(([, , t]) => e.timeStamp - t < 120)
    const time = first ? Math.max(16, e.timeStamp - first[2]) / 1000 : 0
    const limit = (v: number) => Math.max(-2200, Math.min(2200, v))
    b.vx = first ? limit((b.x - first[0]) / time) : 0
    b.vy = first ? limit((b.y - first[1]) / time) : 0
    run()
  }

  function poke(e: React.MouseEvent) {
    // detail is 0 for a key press, which is never the tail end of a drag.
    if (dragged.current && e.detail) { dragged.current = false; return }
    const now = Date.now()
    pokes.current = [...pokes.current.filter((t) => now - t < 2000), now]
    if (airborne.current) {
      // Catching him in the air and poking him up again is the keep-him-up game.
      const count = keepUp.now + 1
      setKeepUp({ now: count, best: Math.max(keepUp.best, count) })
      say(`Keep me up! ${count}`)
    } else {
      say(pokes.current.length >= 3 ? 'Three fast clicks? On a real site that is often someone stuck.' : 'Boop. Click me again while I am in the air.')
    }
    if (prefersReducedMotion()) return
    body.current.vy = -700
    body.current.vx += (Math.random() - 0.5) * 240
    body.current.squashSpeed = -2
    run()
  }

  return (
    <div>
      <div ref={arena} className="relative h-44 border-b border-slate-200">
        {leaf !== null && (
          <svg viewBox="0 0 8 8" width="32" height="32" shapeRendering="crispEdges" aria-hidden="true"
            className="absolute bottom-0" style={{ left: leaf + 24 }}>
            <path fill="#6fbf6a" d="M4 1h3v1h1v3H7v1H6v1H3V6H2V3h1V2h1z" />
            <path fill="#2f5d34" d="M6 2h1v1H6zM5 3h1v1H5zM4 4h1v1H4zM3 5h1v1H3zM2 6h1v1H2zM1 7h1v1H1z" />
          </svg>
        )}
        <button ref={bug} type="button" aria-label="Pip the beetle. Press to make it hop."
          onPointerDown={grab} onPointerMove={drag} onPointerUp={release} onPointerCancel={release} onClick={poke}
          className="absolute left-0 top-0 cursor-grab touch-none select-none active:cursor-grabbing"
          style={{ width: WIDTH, height: HEIGHT }}>
          <span ref={art} className="block origin-bottom">
            <PixelBug width={WIDTH} pose={pose} />
          </span>
        </button>
      </div>
      <div aria-live="polite" className="mt-3 flex min-h-14 flex-col items-center justify-center gap-2 text-sm text-slate-600">
        <p>{help ? help.say : line}</p>
        {help && (
          <button type="button" onClick={() => onGo(help.to)} className="font-semibold text-indigo-600 hover:underline">
            {help.act} →
          </button>
        )}
      </div>
      <div className="mt-2 flex flex-wrap justify-center gap-2 text-sm">
        {HELP.map((h) => (
          <button key={h.ask} type="button" aria-pressed={help === h} onClick={() => setHelp(h)} className={chip(help === h)}>{h.ask}</button>
        ))}
      </div>
      <div className="mt-2 flex flex-wrap items-center justify-center gap-2 text-sm">
        <button type="button" onClick={dropLeaf} disabled={leaf !== null} className={chip(false)}>Drop a leaf</button>
        <button type="button" aria-pressed={moon} onClick={toggleMoon} className={chip(moon)}>Moon gravity</button>
        {(snacks > 0 || keepUp.best > 0) && (
          <span className="text-xs text-slate-500">
            {snacks > 0 && `Leaves eaten: ${snacks}`}{snacks > 0 && keepUp.best > 0 && ' · '}{keepUp.best > 0 && `Best keep-up: ${keepUp.best}`}
          </span>
        )}
      </div>
    </div>
  )
}
