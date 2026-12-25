import { useEffect, useRef, useState } from 'react'
import { animate } from 'animejs'
import { atRest, step, type Body } from '../physics'
import { prefersReducedMotion } from '../motion'
import PixelBug from './PixelBug'

const WIDTH = 80
const HEIGHT = 70

/** Pip can be picked up, thrown and poked. It only moves when the visitor makes it, then walks
    a little way back and stops, so nothing on the page moves for ever. */
export default function Pip() {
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
        for (let left = dt; left > 0; left -= 1 / 120) hit = Math.max(hit, step(b, limits, Math.min(left, 1 / 120)))
        if (hit > 700) dust(b.x + WIDTH / 2, b.y + HEIGHT)
        if (hit > 1300) setLine('Oof. That one is going in the report.')
        if (atRest(b, limits)) {
          b.angle = b.squash = b.squashSpeed = 0
          walking = Math.abs(b.x - limits.right / 2) > 90
          if (!walking) { draw(); return }
        }
      } else {
        const way = Math.sign(limits.right / 2 - b.x)
        b.x += way * 90 * dt
        walked += 90 * dt
        setPose(Math.floor(walked / 9) % 2)
        if (walked > 140 || Math.abs(b.x - limits.right / 2) < 2) { setPose(0); draw(); return }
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
    setLine(pokes.current.length >= 3 ? 'Three fast clicks? On a real site that is often someone stuck.' : 'Boop. See, a button that answers.')
    if (prefersReducedMotion()) return
    body.current.vy = -620
    body.current.vx += (Math.random() - 0.5) * 240
    body.current.squashSpeed = -2
    run()
  }

  return (
    <div>
      <div ref={arena} className="relative h-44 border-b border-slate-200">
        <button ref={bug} type="button" aria-label="Pip the beetle. Press to make it hop."
          onPointerDown={grab} onPointerMove={drag} onPointerUp={release} onPointerCancel={release} onClick={poke}
          className="absolute left-0 top-0 cursor-grab touch-none select-none active:cursor-grabbing"
          style={{ width: WIDTH, height: HEIGHT }}>
          <span ref={art} className="block origin-bottom">
            <PixelBug width={WIDTH} pose={pose} />
          </span>
        </button>
      </div>
      <p aria-live="polite" className="mt-2 min-h-6 text-sm text-slate-500">{line}</p>
    </div>
  )
}
