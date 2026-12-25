/** A small body in a box: gravity, bounces that lose energy, and a squash that springs back.
    Plain numbers only, so it can be checked without a browser. Units are pixels and seconds. */
export type Body = {
  x: number; y: number; vx: number; vy: number
  angle: number // degrees
  squash: number; squashSpeed: number // 0 is its normal shape
}
export type Box = { right: number; floor: number } // the furthest x and y the body may reach

export const GRAVITY = 2400
const BOUNCE = 0.55 // share of speed kept after hitting something
const REST = 90 // slower than this, a bounce just stops

/** Moves the body on by dt seconds. Returns how hard it hit something, or 0. */
export function step(b: Body, box: Box, dt: number, gravity = GRAVITY): number {
  let hit = 0
  b.vy += gravity * dt
  b.x += b.vx * dt
  b.y += b.vy * dt

  if (b.x < 0 || b.x > box.right) {
    b.x = b.x < 0 ? 0 : box.right
    hit = Math.abs(b.vx)
    b.vx = -b.vx * BOUNCE
  }
  if (b.y < 0) {
    b.y = 0
    hit = Math.max(hit, Math.abs(b.vy))
    b.vy = -b.vy * BOUNCE
  }
  const onFloor = b.y >= box.floor
  if (onFloor) {
    b.y = box.floor
    if (b.vy > REST) {
      hit = Math.max(hit, b.vy)
      b.squashSpeed += b.vy * 0.004
      b.vy = -b.vy * BOUNCE
    } else b.vy = 0
    b.vx *= Math.pow(0.02, dt) // friction
    if (Math.abs(b.vx) < 8) b.vx = 0
    // Roll back onto its feet, the short way round.
    b.angle = ((((b.angle + 180) % 360) + 360) % 360) - 180
    b.angle *= Math.pow(0.0005, dt)
  } else b.angle += b.vx * dt * 0.5

  // The squash is a damped spring.
  b.squashSpeed += (-260 * b.squash - 14 * b.squashSpeed) * dt
  b.squash += b.squashSpeed * dt
  b.squash = Math.max(-0.35, Math.min(0.35, b.squash))
  return hit
}

export const atRest = (b: Body, box: Box) =>
  b.y >= box.floor && b.vx === 0 && b.vy === 0 && Math.abs(b.angle) < 0.5
  && Math.abs(b.squash) < 0.005 && Math.abs(b.squashSpeed) < 0.05
