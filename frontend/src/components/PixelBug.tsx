// Pip is a baby ladybird. He sits facing the visitor and turns side-on to crawl.
// One character per pixel: a antenna, m shell, d spots, s shell shine, h head, w eye, p pupil,
// r rosy cheek, k mouth, t tooth, l foot.
const SITTING = [
  '....aa........aa....',
  '.....a........a.....',
  '......a......a......',
  '.....mmmmmmmmmm.....',
  '...mmmhhhhhhhhmmm...',
  '..mshhhhhhhhhhhhmm..',
  '.msdhhhhhhhhhhhhdmm.',
  '.mmmhhhhhhhhhhhhmmm.',
  'mmmmhhhhhhhhhhhhmmmm',
  'mddmhhhhhhhhhhhhmddm',
  'mddmrrhhhhhhhhrrmddm',
  '.mmmhhhhhkkhhhhhmmm.',
  '..mmmmmmmmmmmmmmmm..',
  '....lll......lll....',
]
// Side-on, facing right, belly almost on the ground.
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
  'mmmddmmmmmmhhhhhhrhh',
]
const MOUTH = [
  ['mmmddmmmmmmhhkhhhkh.', '.mmmmmmmmmmmhhkkkh..'],
  ['mmmddmmmmmmhhktktkh.', '.mmmmmmmmmmmhkkkkk..'],
]
// One-pixel stubs, shuffled while it crawls.
const FEET = ['...ll..ll...ll......', '..ll..ll...ll.......']
const INK: Record<string, string> = {
  a: '#e8c87a', m: '#c2334a', d: '#14090b', s: '#f08796', h: '#34343c', w: '#f7f1f2', p: '#0d090a',
  r: '#f08796', k: '#f7f1f2', t: '#f7f1f2', l: '#4b4b55',
}

export type Look = { x: number; y: number }

/** Pip, used for both the mascot and the logo. */
export default function PixelBug({ width, crawl = null, chomp = false, asleep = false, look = { x: 0, y: 0 } }: {
  width: number; crawl?: number | null; chomp?: boolean; asleep?: boolean; look?: Look
}) {
  const sitting = crawl === null
  const rows = sitting ? SITTING : [...BODY, ...MOUTH[chomp ? 1 : 0], FEET[crawl]]
  // Asleep, the side-on eyes become one closed lid each.
  const ink = (c: string, y: number) => (asleep && (c === 'w' || c === 'p') ? (y === 7 && c === 'p' ? 'l' : 'h') : c)
  return (
    <svg viewBox="0 0 20 14" width={width} height={(width * 14) / 20} shapeRendering="crispEdges" aria-hidden="true">
      {rows.flatMap((row, y) => [...row].map((c, x) => c === '.' ? null : (
        <rect key={`${x}-${y}`} x={x} y={y} width="1" height="1" fill={INK[ink(c, y)]} />
      )))}
      {sitting && [4, 12].map((left) => asleep
        ? <path key={left} fill="#f7f1f2" d={`M${left} 8h1v1h-1zM${left + 1} 9h2v1h-2zM${left + 3} 8h1v1h-1z`} />
        : (
          <g key={left}>
            <path fill="#f7f1f2" d={`M${left + 1} 6h2v1h1v3h-1v1h-2v-1h-1v-3h1z`} />
            <g transform={`translate(${look.x} ${look.y})`}>
              <path fill="#0d090a" d={`M${left + 0.5} 7h3v3h-3z`} />
              <path fill="#f7f1f2" d={`M${left + 2.3} 7.2h1v1h-1z`} />
            </g>
          </g>
        ))}
    </svg>
  )
}
