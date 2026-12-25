/** A caterpillar as a chain of points (Verlet integration): each point remembers where it was,
    so speed comes for free, and neighbours are pulled back to a fixed gap. Plain numbers only,
    so it can be checked without a browser. Units are pixels and seconds; points are centres. */
export type Point = { x: number; y: number; px: number; py: number }
export type Box = { left: number; right: number; floor: number } // limits for a point's centre
export type Hold = { index: number; x: number; y: number }

export const GAP = 22
const GRAVITY = 2400
const BOUNCE = 0.45 // share of speed kept after hitting something

const clamp = (v: number, low: number, high: number) => Math.max(low, Math.min(high, v))

/** Moves the chain on by dt seconds. Returns the hardest hit, in pixels per second. */
export function step(points: Point[], box: Box, dt: number, hold?: Hold | null): number {
  let hit = 0
  for (const p of points) {
    const vx = (p.x - p.px) * 0.995
    const vy = (p.y - p.py) * 0.995
    p.px = p.x
    p.py = p.y
    p.x += vx
    p.y += vy + GRAVITY * dt * dt
  }

  // Pull neighbours back to the gap, and stop it folding flat onto itself.
  for (let n = 0; n < 6; n++) {
    for (let i = 1; i < points.length; i++) pull(points[i - 1], points[i], GAP, true)
    for (let i = 2; i < points.length; i++) pull(points[i - 2], points[i], GAP * 1.6, false)
    if (hold) Object.assign(points[hold.index], { x: hold.x, y: hold.y })
  }

  for (const p of points) {
    const vx = p.x - p.px
    const vy = p.y - p.py
    if (p.x < box.left || p.x > box.right) {
      p.x = clamp(p.x, box.left, box.right)
      hit = Math.max(hit, Math.abs(vx) / dt)
      p.px = p.x + vx * BOUNCE
    }
    if (p.y < 0) {
      p.y = 0
      p.py = p.y + vy * BOUNCE
    }
    if (p.y > box.floor) {
      p.y = box.floor
      const speed = vy / dt
      hit = Math.max(hit, speed)
      p.py = speed > 160 ? p.y + vy * BOUNCE : p.y
      p.px = p.x - (p.x - p.px) * 0.8 // friction
    }
  }
  return hit
}

function pull(a: Point, b: Point, gap: number, both: boolean) {
  const dx = b.x - a.x
  const dy = b.y - a.y
  const d = Math.hypot(dx, dy) || 0.001
  if (!both && d >= gap) return
  const move = ((d - gap) / d) * (both ? 0.5 : 0.15)
  a.x += dx * move
  a.y += dy * move
  b.x -= dx * move
  b.y -= dy * move
}

/** The fastest any point is moving. */
export const speed = (points: Point[], dt: number) =>
  Math.max(...points.map((p) => Math.hypot(p.x - p.px, p.y - p.py) / dt))
