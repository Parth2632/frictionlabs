export type Stroke = { x: number; at: number }

/** Rubbing back and forth: the pointer turns round at least three times within 1.5 seconds. */
export function isPetting(moves: Stroke[]): boolean {
  if (!moves.length) return false
  const last = moves[moves.length - 1].at
  let turns = 0
  let way = 0
  let from: number | null = null
  for (const m of moves.filter((m) => last - m.at <= 1500)) {
    if (from === null) { from = m.x; continue }
    if (Math.abs(m.x - from) < 8) continue // a tremble is not a stroke
    const now = Math.sign(m.x - from)
    if (way && now !== way) turns++
    way = now
    from = m.x
  }
  return turns >= 3
}
