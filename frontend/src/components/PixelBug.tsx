// One character per pixel: a antenna, h head, w eye, p pupil, m shell, d spots and seam.
const ART = [
  '....a......a....',
  '.....a....a.....',
  '.....hhhhhh.....',
  '....hwwhhwwh....',
  '....hwphhpwh....',
  '..mmmhhhhhhmmm..',
  '.mmmmmmddmmmmmm.',
  'mmddmmmddmmmddmm',
  'mmddmmmddmmmddmm',
  'mmmmmmmddmmmmmmm',
  '.mmddmmddmmddmm.',
  '..mmmmmddmmmmm..',
]
// Two leg poses, swapped while it walks.
const LEGS = [
  ['..l..l....l..l..', '.l...l....l...l.'],
  ['...l.l....l.l...', '...l..l..l..l...'],
]
const INK: Record<string, string> = {
  a: '#ff9d7c', h: '#2f6b58', w: '#eef2f0', p: '#0b0d0c', m: '#5fd3ac', d: '#12231e', l: '#83e3c3',
}

const pixels = (rows: string[], top: number) => rows.flatMap((row, y) => [...row].map((c, x) =>
  c === '.' ? null : <rect key={`${x}-${y}`} x={x} y={y + top} width="1" height="1" fill={INK[c]} />))

/** Pip the beetle, used for both the mascot and the logo. */
export default function PixelBug({ width, pose = 0 }: { width: number; pose?: number }) {
  return (
    <svg viewBox="0 0 16 14" width={width} height={(width * 14) / 16} shapeRendering="crispEdges" aria-hidden="true">
      {pixels(ART, 0)}
      {pixels(LEGS[pose], 12)}
    </svg>
  )
}
