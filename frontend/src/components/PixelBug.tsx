// Pip is a ladybird seen from the side, facing right. One character per pixel:
// a antenna, m shell, d spots, s shell shine, h head, w eye, p pupil, k mouth, l leg.
const BODY = [
  '....................',
  '............aa...aa.',
  '.............a..a...',
  '.............a..a...',
  '......mmmm..www.www.',
  '....mssmmmmwwwwwwww.',
  '...mssddmmmwppwwwppw',
  '..msmmddmmmwppwwwppw',
  '.mmmmmmmmddhwwhhhwwh',
  '.mmmmmmmmddhhhhhhhhh',
  'mmmddmmmmmmhhhhhhhhh',
]
// The bottom of the body and head, with the mouth shut or open wide.
const MOUTH = [
  ['mmmddmmmmmmhhkhhhkh.', '.mmmmmmmmmmmhhkkkh..'],
  ['mmmddmmmmmmhhkkkkkh.', '.mmmmmmmmmmmhkkkkk..'],
]
// One-pixel stubs, shuffled while he walks, so he looks like he is crawling.
const LEGS = [
  ['...ll..ll...ll......'],
  ['..ll..ll...ll.......'],
]
const INK: Record<string, string> = {
  a: '#e8c87a', m: '#c2334a', d: '#14090b', s: '#f08796', h: '#34343c', w: '#f7f1f2', p: '#0d090a',
  k: '#14090b', t: '#f7f1f2', l: '#4b4b55',
}

const BUG_ROWS = 14
const BUG_COLUMNS = 20

/** Pip the ladybird, used for both the mascot and the logo. */
export default function PixelBug({ width, pose = 0, chomp = false, asleep = false, tucked = false, look = { x: 0, y: 0 } }: {
  width: number; pose?: number; chomp?: boolean; asleep?: boolean
  tucked?: boolean // lying down, legs folded under him
  look?: { x: number; y: number } // where the pupils point, in pixels of the drawing
}) {
  const rows = [...BODY, ...MOUTH[chomp ? 1 : 0], ...(tucked ? [] : LEGS[pose])]
  // Asleep, the eyes become one closed lid each.
  const ink = (c: string, y: number) => (asleep && (c === 'w' || c === 'p') ? (y === 7 && c === 'p' ? 'l' : 'h') : c)
  return (
    <svg viewBox={`0 0 ${BUG_COLUMNS} ${BUG_ROWS}`} width={width} height={(width * BUG_ROWS) / BUG_COLUMNS}
      shapeRendering="crispEdges" aria-hidden="true">
      {rows.flatMap((row, y) => [...row].map((c, x) => c === '.' ? null : (
        // Behind an open eye's pupil is more white, so the pupil can move across it.
        <rect key={`${x}-${y}`} x={x} y={y} width="1" height="1" fill={INK[c === 'p' && !asleep ? 'w' : ink(c, y)]} />
      )))}
      {!asleep && (
        <g transform={`translate(${look.x} ${look.y})`} fill={INK.p}>
          {rows.flatMap((row, y) => [...row].map((c, x) => c === 'p' ? <rect key={`p${x}-${y}`} x={x} y={y} width="1" height="1" /> : null))}
        </g>
      )}
    </svg>
  )
}
