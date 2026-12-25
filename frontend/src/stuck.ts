export type Click = { x: number; y: number; at: number }

/** Three clicks on about the same spot within two seconds: someone expected something to happen. */
export function isStuck(clicks: Click[]): boolean {
  if (clicks.length < 3) return false
  const [a, b, c] = clicks.slice(-3)
  return c.at - a.at <= 2000 && [b, c].every((p) => Math.hypot(p.x - a.x, p.y - a.y) <= 30)
}
