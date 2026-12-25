import { useEffect, useRef, useState } from 'react'
import { animate } from 'animejs'
import { GAP, speed, step, type Box, type Hold, type Point } from '../physics'
import { prefersReducedMotion } from '../motion'
import { Segment } from './PixelBug'

const SIZE = 36
const HALF = SIZE / 2
const PARTS = 7 // the head is number 0

/** Pip the caterpillar can be picked up by any part, thrown and poked. It only moves when the
    visitor makes it, then crawls back into line and stops. */
export default function Pip() {
  const arena = useRef<HTMLDivElement>(null)
  const parts = useRef<(HTMLElement | null)[]>([])
  const chain = useRef<Point[]>([])
  const hold = useRef<Hold | null>(null)
  const frame = useRef(0)
  const facing = useRef(1)
  const moved = useRef(0)
  const pokes = useRef<number[]>([])
  const [line, setLine] = useState('I’m Pip. Pick me up by any bit of me.')

  const box = (): Box => ({ left: HALF, right: arena.current!.clientWidth - HALF, floor: arena.current!.clientHeight - HALF + 2 })

  function draw() {
    chain.current.forEach((p, i) => {
      const flip = i === 0 ? ` scaleX(${facing.current})` : ''
      parts.current[i]!.style.transform = `translate(${p.x - HALF}px, ${p.y - HALF}px)${flip}`
    })
  }

  /** Stretched out on the floor, in the middle. */
  function lineUp() {
    const b = box()
    const start = (b.left + b.right) / 2 + (GAP * (PARTS - 1)) / 2
    chain.current = Array.from({ length: PARTS }, (_, i) => ({ x: start - i * GAP, y: b.floor, px: start - i * GAP, py: b.floor }))
    facing.current = 1
    draw()
  }

  // Runs only while something is moving: first it falls and flops, then it crawls into line.
  function run() {
    cancelAnimationFrame(frame.current)
    let last = performance.now()
    let still = 0
    let crawled = -1 // seconds of crawling so far, or -1 while loose
    const tick = (now: number) => {
      const dt = Math.min(0.1, (now - last) / 1000)
      last = now
      const points = chain.current
      const b = box()
      if (crawled < 0) {
        // Small fixed slices, so a slow frame does not put it into slow motion.
        const slices = Math.max(1, Math.round(dt * 120))
        let hit = 0
        for (let n = 0; n < slices; n++) hit = Math.max(hit, step(points, b, 1 / 120, hold.current))
        if (hit > 900 && !hold.current) dust(points[0].x, b.floor + HALF)
        if (hit > 1700) setLine('Oof. That one is going in the report.')
        still = !hold.current && speed(points, 1 / 120) < 25 ? still + dt : 0
        if (still > 0.3) {
          crawled = 0
          facing.current = points[0].x > (b.left + b.right) / 2 ? -1 : 1
        }
      } else {
        crawled += dt
        const way = facing.current
        const head = points[0]
        head.x = Math.max(b.left, Math.min(b.right, head.x + way * 70 * dt))
        points.forEach((p, i) => {
          // Each part heads for its place behind the one in front, humping as it goes.
          if (i) p.x += (points[i - 1].x - way * GAP - p.x) * Math.min(1, 6 * dt)
          p.x = Math.max(b.left, Math.min(b.right, p.x))
          const hump = crawled < 1.8 ? Math.max(0, Math.sin(crawled * 9 - i * 0.9)) * 9 : 0
          p.y = b.floor - hump
          p.px = p.x
          p.py = p.y
        })
        if (crawled >= 1.8) { draw(); return }
      }
      draw()
      frame.current = requestAnimationFrame(tick)
    }
    frame.current = requestAnimationFrame(tick)
  }

  function dust(x: number, y: number) {
    for (let i = 0; i < 8; i++) {
      const bit = document.createElement('i')
      bit.className = 'pointer-events-none absolute h-1.5 w-1.5 bg-slate-500'
      bit.style.left = `${x}px`
      bit.style.top = `${y - 6}px`
      arena.current!.append(bit)
      animate(bit, {
        translateX: [0, (i - 3.5) * 14], translateY: [0, -8 - Math.random() * 24], opacity: [0.9, 0],
        duration: 400, ease: 'out(3)', onComplete: () => bit.remove(),
      })
    }
  }

  useEffect(() => {
    lineUp()
    window.addEventListener('resize', lineUp)
    return () => { window.removeEventListener('resize', lineUp); cancelAnimationFrame(frame.current) }
  }, [])

  const at = (e: React.PointerEvent) => {
    const a = arena.current!.getBoundingClientRect()
    const b = box()
    return { x: Math.max(b.left, Math.min(b.right, e.clientX - a.left)), y: Math.max(0, Math.min(b.floor, e.clientY - a.top)) }
  }

  function grab(index: number, e: React.PointerEvent) {
    e.currentTarget.setPointerCapture(e.pointerId)
    moved.current = 0
    hold.current = { index, ...at(e) }
    if (!prefersReducedMotion()) run()
  }

  function drag(e: React.PointerEvent) {
    const held = hold.current
    if (!held) return
    const next = at(e)
    moved.current += Math.abs(next.x - held.x) + Math.abs(next.y - held.y)
    hold.current = { index: held.index, ...next }
    if (prefersReducedMotion()) {
      // No swinging about: the whole body simply moves along the floor with the pointer.
      const dx = next.x - held.x
      chain.current.forEach((p) => { p.x = p.px = p.x + dx })
      draw()
    }
  }

  // Letting go is enough to throw it: each point keeps the speed it had.
  const release = () => { hold.current = null }

  function poke(e: React.MouseEvent) {
    // detail is 0 for a key press, which is never the tail end of a drag.
    if (e.detail && moved.current > 6) return
    const now = Date.now()
    pokes.current = [...pokes.current.filter((t) => now - t < 2000), now]
    setLine(pokes.current.length >= 3 ? 'Three fast clicks? On a real site that is often someone stuck.' : 'Boop. See, a button that answers.')
    if (prefersReducedMotion()) return
    // A ripple of a hop, head first.
    chain.current.forEach((p, i) => { p.py = p.y + 6 - i * 0.6; p.px = p.x })
    run()
  }

  return (
    <div>
      <div ref={arena} className="relative h-44 border-b border-slate-200">
        {Array.from({ length: PARTS }, (_, i) => {
          const shared = {
            ref: (el: HTMLElement | null) => { parts.current[i] = el },
            onPointerDown: (e: React.PointerEvent) => grab(i, e),
            onPointerMove: drag, onPointerUp: release, onPointerCancel: release, onClick: poke,
            className: 'absolute left-0 top-0 cursor-grab touch-none select-none active:cursor-grabbing',
            style: { zIndex: PARTS - i },
          }
          // One button for keyboards and screen readers; the rest of the body is for the pointer.
          return i === 0 ? (
            <button key={i} type="button" aria-label="Pip the caterpillar. Press to make it hop." {...shared}>
              <Segment head size={SIZE} />
            </button>
          ) : (
            <div key={i} aria-hidden="true" {...shared}>
              <Segment head={false} size={SIZE} />
            </div>
          )
        })}
      </div>
      <p aria-live="polite" className="mt-2 min-h-6 text-sm text-slate-500">{line}</p>
    </div>
  )
}
