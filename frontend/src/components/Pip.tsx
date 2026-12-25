import { useEffect, useRef, useState } from 'react'
import { animate } from 'animejs'
import { GRAVITY, atRest, step, type Body } from '../physics'
import { isPetting, type Stroke } from '../pet'
import { prefersReducedMotion } from '../motion'
import PixelBug from './PixelBug'
import FollowPip from './FollowPip'

const WIDTH = 104
const HEIGHT = 73
const FOOD = 50 // width of the stem of aphids
const MEAL = 1.8 // seconds of chewing
const MOON = 420
const NAP = 7000 // milliseconds asleep, unless poked
const BEDSIDE = 12 // where he stands to be on the mattress

const HEART = '<svg viewBox="0 0 7 6" width="18" height="15" shape-rendering="crispEdges"><path fill="#f08796" d="M1 0h2v1h1V0h2v1h1v2H6v1H5v1H4v1H3V5H2V4H1V3H0V1h1z"/></svg>'

// Pip's answers. They are fixed text, so he never makes anything up.
const HELP = [
  { ask: 'How do I start?', say: 'Give me a web address, one task and who your visitors are. Or borrow a demo.', act: 'Fill in a demo', to: 'demo' },
  { ask: 'What can you find?', say: 'Things that stop a visitor: dead buttons, lost typing, vague errors and silent saves.', act: 'Show me', to: 'examples' },
  { ask: 'Is it safe to run?', say: 'Test only sites you own or may test. Runs use fake data and stop at card forms, logins and CAPTCHAs.', act: 'Test my site', to: 'form' },
] as const
export type PipTarget = (typeof HELP)[number]['to']

const typing = () => !!document.activeElement?.matches('input, textarea, select')

const chip = (on: boolean) => `rounded-full border px-3.5 py-1.5 transition disabled:opacity-40 ${on
  ? 'border-indigo-500 bg-indigo-50 text-indigo-700' : 'border-slate-200 text-slate-500 hover:border-indigo-300 hover:text-slate-800'}`

function Aphid() {
  return (
    <svg viewBox="0 0 8 5" width="32" height="20" shapeRendering="crispEdges" aria-hidden="true">
      <path fill="#b7e26a" d="M2 0h3v1h1v1h2v2H1V1h1z" />
      <path fill="#14090b" d="M6 2h1v1H6z" />
      <path fill="#6e8f3a" d="M2 4h1v1H2zM5 4h1v1H5z" />
    </svg>
  )
}

/** Pip can be picked up, thrown, poked, petted and hand-fed. Left alone, he strolls, naps or
    finds a snack, unless the visitor prefers reduced motion. */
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
  const facing = useRef(1) // 1 right, -1 left
  const [chomp, setChomp] = useState(false)
  const [aphids, setAphids] = useState(3)
  const [happy, setHappy] = useState(false) // being petted
  const [look, setLook] = useState({ x: 0, y: 0 })
  const [treat, setTreat] = useState<{ x: number; y: number } | null>(null) // the aphid being carried
  const carry = useRef<{ x: number; y: number; moved: number } | null>(null)
  const carried = useRef(false)
  const strokes = useRef<Stroke[]>([])
  const calm = useRef(0)
  const wiggle = useRef<HTMLSpanElement>(null)

  const say = (text: string) => { setHelp(null); setLine(text) }

  const [asleep, setAsleep] = useState(false)
  const nap = useRef(0)
  const busy = useRef(false) // the animation loop is running
  const toBed = useRef(false) // on his way to sleep
  const slept = useRef(false) // was asleep when last pressed
  const stroll = useRef<number | null>(null) // somewhere he has decided to wander to
  const fed = useRef(false) // whether the visitor put the food there

  function wake() {
    clearTimeout(nap.current)
    toBed.current = false
    setAsleep(false)
  }

  const [bubble, setBubble] = useState('')
  const [still, setStill] = useState(false) // the visitor has asked him to stop
  const pointer = useRef<{ x: number; at: number } | null>(null)
  const turn = useRef(0)
  const timers = useRef<number[]>([])

  const later = (ms: number, then: () => void) => { timers.current.push(window.setTimeout(then, ms)) }

  // What he mutters. It is not announced to screen readers, which would never get any peace.
  function mutter(text: string) {
    setBubble(text)
    later(1700, () => setBubble((now) => (now === text ? '' : now)))
  }

  function gnash() {
    for (let i = 0; i < 8; i++) later(i * 140, () => setChomp(i % 2 === 0))
  }

  function hop(speed = 520) {
    body.current.vy = -speed
    body.current.squashSpeed = -1.5
    run()
  }

  // Whenever he is free he starts the next thing on his list.
  function potter() {
    const around = arena.current!.getBoundingClientRect()
    const seen = around.bottom > 0 && around.top < window.innerHeight
    if (still || typing() || busy.current || grip.current || carry.current || happy || food.current !== null || asleep || !seen || document.hidden) return
    const limits = box()
    const acts = [
      () => { // come over to wherever the visitor's mouse is
        const p = pointer.current
        const near = p && Date.now() - p.at < 8000
        stroll.current = near ? Math.max(0, Math.min(limits.right, p.x - around.left - WIDTH / 2)) : Math.random() * limits.right
        mutter(near ? 'Whatcha doing?' : 'Patrolling...')
        run()
      },
      () => { mutter('Boing!'); hop() },
      () => { mutter('Snack time'); dropFood(false) },
      () => { mutter('Poke me!'); hop(300); gnash() },
      () => {
        stroll.current = Math.random() * limits.right
        mutter('Any bugs here?')
        run()
      },
      () => { // off to bed
        toBed.current = true
        stroll.current = BEDSIDE
        mutter('Bedtime...')
        run()
      },
    ]
    acts[turn.current++ % acts.length]()
  }
  function sleep() {
    setAsleep(true)
    setBubble('')
    nap.current = window.setTimeout(() => { setAsleep(false); mutter('Good nap.') }, NAP)
  }

  const habit = useRef(potter)
  useEffect(() => { habit.current = potter })
  useEffect(() => {
    const watch = (e: PointerEvent) => { pointer.current = { x: e.clientX, at: Date.now() } }
    window.addEventListener('pointermove', watch, { passive: true })
    const pending = timers.current
    const timer = prefersReducedMotion() ? 0 : window.setInterval(() => habit.current(), 1800)
    return () => {
      window.removeEventListener('pointermove', watch)
      window.clearInterval(timer)
      clearTimeout(nap.current)
      pending.forEach(clearTimeout)
    }
  }, [])

  // While the visitor is filling something in, he finishes up and keeps quiet.
  useEffect(() => {
    const hush = () => {
      if (!typing()) return
      stroll.current = null
      setBubble('')
    }
    document.addEventListener('focusin', hush)
    return () => document.removeEventListener('focusin', hush)
  }, [])

  function greet() {
    if (asleep || still || typing() || busy.current || grip.current || prefersReducedMotion()) return
    wake()
    mutter('Oh, hi!')
    gnash()
  }

  function eat() {
    food.current = null
    setLeaf(null)
    setChomp(false)
    if (!fed.current) return
    setSnacks((n) => n + 3)
    say('Burp. A real ladybird eats about 50 of those a day.')
  }

  function dropFood(byVisitor = true, at?: number) {
    wake()
    stroll.current = null
    fed.current = byVisitor
    const limits = box()
    // Somewhere far enough from him to be worth the walk.
    const half = (limits.right - 2 * WIDTH) / 2
    const x = at ?? WIDTH + (body.current.x > limits.right / 2 ? 0 : half) + Math.random() * half
    if (prefersReducedMotion()) { eat(); return }
    food.current = x
    setLeaf(x)
    setAphids(3)
    if (byVisitor) say('Aphids! My favourite.')
    run()
  }

  // Petting: rub the pointer back and forth over him.
  function stroke(e: React.PointerEvent) {
    if (asleep || grip.current || e.buttons || e.pointerType !== 'mouse') return
    strokes.current = [...strokes.current.slice(-30), { x: e.clientX, at: e.timeStamp }]
    if (!isPetting(strokes.current) || body.current.y < box().floor - 4) return
    strokes.current = []
    cancelAnimationFrame(frame.current)
    busy.current = false
    stroll.current = null
    wake()
    setPose(0)
    setHappy(true)
    mutter('Mmm, more.')
    clearTimeout(calm.current)
    calm.current = window.setTimeout(() => setHappy(false), 1600)
    if (prefersReducedMotion()) return
    animate(wiggle.current!, { rotate: [0, -7, 7, -4, 0], duration: 500, ease: 'inOut(2)' })
    for (let i = 0; i < 3; i++) {
      const heart = document.createElement('i')
      heart.className = 'pointer-events-none absolute'
      heart.innerHTML = HEART
      heart.style.left = `${body.current.x + 20 + i * 28}px`
      heart.style.top = `${body.current.y - 6}px`
      arena.current!.append(heart)
      animate(heart, {
        translateY: [0, -46 - Math.random() * 20], opacity: [1, 0], scale: [0.6, 1.2],
        delay: i * 110, duration: 800, ease: 'out(2)', onComplete: () => heart.remove(),
      })
    }
  }

  // Hand-feeding: carry an aphid to his mouth, or put it down and he will walk to it.
  const mouth = () => ({ x: body.current.x + WIDTH * (facing.current > 0 ? 0.85 : 0.15), y: body.current.y + HEIGHT * 0.7 })

  function spot(e: React.PointerEvent) {
    const a = arena.current!.getBoundingClientRect()
    return {
      x: Math.max(0, Math.min(arena.current!.clientWidth, e.clientX - a.left)),
      y: Math.max(0, Math.min(arena.current!.clientHeight, e.clientY - a.top)),
    }
  }

  function pick(e: React.PointerEvent) {
    e.currentTarget.setPointerCapture(e.pointerId)
    carry.current = { ...spot(e), moved: 0 }
    carried.current = false
    cancelAnimationFrame(frame.current)
    busy.current = false
    stroll.current = food.current = null
    setLeaf(null)
    setPose(0)
    wake()
  }

  function offer(e: React.PointerEvent) {
    const held = carry.current
    if (!held) return
    const at = spot(e)
    carry.current = { ...at, moved: held.moved + Math.abs(at.x - held.x) + Math.abs(at.y - held.y) }
    if (carry.current.moved <= 6) return
    setTreat(at)
    // He turns to watch it, and opens up when it is near.
    facing.current = at.x > body.current.x + WIDTH / 2 ? 1 : -1
    draw()
    const m = mouth()
    const toward = (d: number) => (Math.abs(d) < 12 ? 0 : Math.sign(d) * 0.5)
    // The drawing is mirrored when he faces left, so sideways is mirrored too.
    setLook({ x: toward(at.x - m.x) * facing.current, y: toward(at.y - m.y) })
    setChomp(Math.hypot(at.x - m.x, at.y - m.y) < 60)
  }

  function letGo() {
    const held = carry.current
    if (!held) return
    carry.current = null
    setTreat(null)
    setLook({ x: 0, y: 0 })
    setChomp(false)
    if (held.moved <= 6) return // a plain press: the click handles it
    carried.current = true
    const m = mouth()
    if (Math.hypot(held.x - m.x, held.y - m.y) < 45) {
      setSnacks((n) => n + 1)
      say('Nom. Thank you.')
      gnash()
    } else dropFood(true, Math.max(0, Math.min(arena.current!.clientWidth - FOOD, held.x - FOOD / 2)))
  }

  function press(e: React.MouseEvent) {
    if (carried.current && e.detail) { carried.current = false; return }
    dropFood()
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
    art.current!.style.transform = `rotate(${b.angle}deg) scale(${facing.current * (1 + b.squash)}, ${1 - b.squash})`
  }

  // Runs only while something is moving.
  function run() {
    cancelAnimationFrame(frame.current)
    busy.current = true
    const stop = () => { busy.current = false; draw() }
    let last = performance.now()
    let walked = 0
    let walking = false
    let chewing = 0 // seconds spent on this meal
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
          walking = food.current !== null || stroll.current !== null
          if (!walking) { stop(); return }
        }
      } else {
        // Beside the food, on whichever side it is coming from, mouth first.
        const left = food.current !== null && b.x + WIDTH / 2 < food.current + FOOD / 2
        const goal = food.current === null ? Math.min(stroll.current ?? b.x, limits.right)
          : Math.max(0, Math.min(limits.right, left ? food.current - WIDTH + 10 : food.current + FOOD - 10))
        const way = Math.sign(goal - b.x)
        if (way && Math.abs(goal - b.x) > 1) facing.current = way
        const stride = Math.min(Math.abs(goal - b.x), (food.current !== null ? 220 : toBed.current ? 150 : 70) * dt)
        b.x += way * stride
        walked += stride
        setPose(Math.floor(walked / 9) % 2)
        const there = Math.abs(b.x - goal) < 2
        if (there && food.current !== null) {
          setPose(0)
          facing.current = left ? 1 : -1
          chewing += dt
          const bite = Math.floor(chewing / 0.18) % 2
          setChomp(bite === 1)
          setAphids(Math.max(0, 3 - Math.floor(chewing / (MEAL / 3))))
          b.squash = bite * 0.07
          if (chewing >= MEAL) { b.squash = 0; eat(); stop(); return }
        } else if (there) {
          setPose(0)
          stroll.current = null
          if (toBed.current) {
            toBed.current = false
            facing.current = -1 // head on the pillow
            sleep()
          }
          stop()
          return
        }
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
    busy.current = false
    stroll.current = null
    slept.current = asleep
    wake()
    e.currentTarget.setPointerCapture(e.pointerId)
    setHappy(false)
    const a = arena.current!.getBoundingClientRect()
    const b = body.current
    grip.current = { dx: e.clientX - a.left - b.x, dy: e.clientY - a.top - b.y, moved: 0, trail: [] }
    dragged.current = false
    setChomp(false)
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
    b.angle = Math.max(-25, Math.min(25, (x - b.x) * 2)) * Math.min(1, (limits.floor - y) / 40) // it swings as it is carried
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
    if (dragged.current && e.detail) { dragged.current = false; slept.current = false; return }
    const woken = slept.current || asleep
    slept.current = false
    wake()
    if (woken) { // a poke only wakes him; it does not also send him flying
      mutter('I am up!')
      say('Yawn. All right, what did I miss?')
      return
    }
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
      <FollowPip home={arena} />
      <div ref={arena} className="relative h-44 border-b border-slate-200">
        {asleep && (
          <svg viewBox="0 0 32 12" width="128" height="48" shapeRendering="crispEdges" aria-hidden="true" className="absolute bottom-0 left-0">
            <path fill="#8a5a3c" d="M0 0h3v12H0zM30 6h2v6h-2zM3 9h27v2H3z" />
            <path fill="#eadfe1" d="M3 7h27v2H3z" />
            <path fill="#f7f1f2" d="M4 5h7v2H4z" />
          </svg>
        )}
        {leaf !== null && (
          <svg viewBox="0 0 10 12" width={FOOD} height="60" shapeRendering="crispEdges" aria-hidden="true"
            className="absolute bottom-0" style={{ left: leaf }}>
            {/* A stem with two leaves, and the aphids still left on it. */}
            <path fill="#3f7a43" d="M4 3h1v9H4zM1 8h3v1H1zM2 7h2v1H2zM5 5h3v1H5zM5 4h2v1H5z" />
            {[[3, 2], [6, 3], [1, 6]].slice(0, aphids).map(([x, y]) => (
              <g key={`${x}-${y}`}>
                <path fill="#b7e26a" d={`M${x} ${y}h3v1h-3z`} />
                <path fill="#14090b" d={`M${x + 2} ${y}h1v1h-1z`} />
              </g>
            ))}
          </svg>
        )}
        <button ref={bug} type="button" aria-label="Pip the beetle. Press to make it hop."
          onPointerDown={grab} onPointerMove={(e) => { drag(e); stroke(e) }} onPointerUp={release} onPointerCancel={release} onLostPointerCapture={release} onClick={poke} onPointerEnter={greet}
          className="absolute left-0 top-0 cursor-grab touch-none select-none active:cursor-grabbing"
          style={{ width: WIDTH, height: HEIGHT }}>
          <span ref={art} className="block origin-bottom">
            <span ref={wiggle} className={`block origin-bottom ${asleep ? '-translate-y-3.5' : ''}`}>
              <PixelBug width={WIDTH} pose={pose} chomp={chomp} asleep={asleep || happy} tucked={asleep} look={look} />
            </span>
          </span>
          <span aria-hidden="true" className={`pointer-events-none absolute -top-9 left-1/2 -translate-x-1/2 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs text-slate-700 ${bubble ? '' : 'hidden'}`}>{bubble}</span>
          {asleep && <span aria-hidden="true" className="absolute -right-6 -top-5 animate-pulse font-display text-lg text-slate-500">z z Z</span>}
        </button>
        {asleep && body.current.x < BEDSIDE + 8 && (
          <svg viewBox="0 0 15 15" width="60" height="60" shapeRendering="crispEdges" aria-hidden="true"
            className="pointer-events-none absolute bottom-3 left-[58px] z-10">
            {/* Humped over his shell, with the sheet turned down by his head. */}
            <path fill="#3f5f8a" d="M1 0h6v1h4v2h2v2h1v2h1v8H0V1h1z" />
            <path fill="#9fbfe0" d="M0 1h3v14H0z" />
          </svg>
        )}
        <button type="button" aria-label="An aphid. Drag it to Pip, or press to put food down for him."
          onPointerDown={pick} onPointerMove={offer} onPointerUp={letGo} onPointerCancel={letGo} onLostPointerCapture={letGo} onClick={press}
          className="absolute bottom-1 right-1 z-10 cursor-grab touch-none select-none rounded-lg border border-dashed border-slate-300 p-2 active:cursor-grabbing">
          <Aphid />
        </button>
        {treat && (
          <span aria-hidden="true" className="pointer-events-none absolute z-20 -ml-4 -mt-3" style={{ left: treat.x, top: treat.y }}>
            <Aphid />
          </span>
        )}
      </div>
      <p className="mt-1 text-right text-xs text-slate-500">Rub me to pet me. Drag the aphid to feed me.</p>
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
        <button type="button" aria-pressed={still} onClick={() => { wake(); setBubble(''); setStill(!still) }} className={chip(still)}>Sit still</button>
        <button type="button" aria-pressed={moon} onClick={toggleMoon} className={chip(moon)}>Moon gravity</button>
        {(snacks > 0 || keepUp.best > 0) && (
          <span className="text-xs text-slate-500">
            {snacks > 0 && `Aphids eaten: ${snacks}`}{snacks > 0 && keepUp.best > 0 && ' · '}{keepUp.best > 0 && `Best keep-up: ${keepUp.best}`}
          </span>
        )}
      </div>
    </div>
  )
}
