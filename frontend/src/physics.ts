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
  if (b.y >= box.floor) {
    // Always a perfect landing: on its feet, no second bounce, hardly any slide.
    b.y = box.floor
    if (b.vy > REST) {
      hit = Math.max(hit, b.vy)
      b.squashSpeed += b.vy * 0.004
    }
    b.vy = 0
    b.vx *= Math.pow(0.001, dt)
    if (Math.abs(b.vx) < 8) b.vx = 0
    b.angle = 0
  } else {
    // A small lean in the air, flattening out before the ground so no corner dips under it.
    b.angle = Math.max(-14, Math.min(14, b.vx * 0.01)) * Math.min(1, (box.floor - b.y) / 40)
  }

  // The squash is a damped spring.
  b.squashSpeed += (-260 * b.squash - 14 * b.squashSpeed) * dt
  b.squash += b.squashSpeed * dt
  b.squash = Math.max(-0.35, Math.min(0.35, b.squash))
  return hit
}

export const atRest = (b: Body, box: Box) =>
  b.y >= box.floor && b.vx === 0 && b.vy === 0 && Math.abs(b.angle) < 0.5
  && Math.abs(b.squash) < 0.005 && Math.abs(b.squashSpeed) < 0.05
