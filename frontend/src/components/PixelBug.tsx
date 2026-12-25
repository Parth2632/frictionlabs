// One character per pixel: a antenna, m body, d shade, w eye, p pupil, l feet.
const HEAD = [
  '..a......a..',
  '...a....a...',
  '...mmmmmm...',
  '..mmmmmmmm..',
  '.mwwmmmmwwm.',
  '.mwpmmmmpwm.',
  'mmmmmmmmmmmm',
  'mmmmpmmpmmmm',
  '.mmmmppmmmm.',
  '..mmmmmmmm..',
  '...mmmmmm...',
  '............',
]
const BODY = [
  '............',
  '............',
  '....mmmm....',
  '..mmmmmmmm..',
  '.mmmmddmmmm.',
  '.mmmddddmmm.',
  '.mmmmddmmmm.',
  '.mmmmmmmmmm.',
  '..mmmmmmmm..',
  '....mmmm....',
  '...l....l...',
  '..ll....ll..',
]
const INK: Record<string, string> = {
  a: '#ff9d7c', m: '#5fd3ac', d: '#2f6b58', w: '#eef2f0', p: '#0b0d0c', l: '#83e3c3',
}

const pixels = (rows: string[], left = 0) => rows.flatMap((row, y) => [...row].map((c, x) =>
  c === '.' ? null : <rect key={`${left}-${x}-${y}`} x={x + left} y={y} width="1" height="1" fill={INK[c]} />))

/** One piece of the caterpillar. */
export function Segment({ head, size }: { head: boolean; size: number }) {
  return (
    <svg viewBox="0 0 12 12" width={size} height={size} shapeRendering="crispEdges" aria-hidden="true">
      {pixels(head ? HEAD : BODY)}
    </svg>
  )
}

/** The whole caterpillar, small, for the logo. */
export default function PixelBug({ width }: { width: number }) {
  return (
    <svg viewBox="0 0 28 12" width={width} height={(width * 12) / 28} shapeRendering="crispEdges" aria-hidden="true">
      {pixels(BODY, 0)}
      {pixels(BODY, 8)}
      {pixels(HEAD, 16)}
    </svg>
  )
}
