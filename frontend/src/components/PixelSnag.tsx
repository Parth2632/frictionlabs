import type { Ref } from 'react'

// One character per pixel: m body, w eye, k mouth, o antenna tip.
const ART = [
  '.........oo...',
  '.........oo...',
  '.......mm.....',
  '......m.......',
  '....mmmmmm....',
  '..mmmmmmmmmm..',
  '.mmmmmmmmmmmm.',
  '.mwwwmmmmwwwm.',
  'mmwwwmmmmwwwmm',
  'mmwwwmmmmwwwmm',
  'mmmmmmmmmmmmmm',
  'mmmmkmmmmkmmmm',
  'mmmmmkkkkmmmmm',
  '.mmmmmmmmmmmm.',
  '..mmmmmmmmmm..',
]
const INK: Record<string, string> = { m: '#5fd3ac', w: '#eef2f0', k: '#0b0d0c', o: '#ff9d7c' }

/** Snag drawn in pixels, used for both the mascot and the logo. */
export default function PixelSnag({ size, pupils, ref }: {
  size: number
  pupils?: Ref<SVGGElement>
  ref?: Ref<SVGSVGElement>
}) {
  return (
    <svg ref={ref} viewBox="0 0 14 15" width={size} height={(size * 15) / 14} shapeRendering="crispEdges"
      aria-hidden="true" className="origin-bottom">
      {ART.flatMap((row, y) => [...row].map((c, x) =>
        c === '.' ? null : <rect key={`${x}-${y}`} x={x} y={y} width="1" height="1" fill={INK[c]} />))}
      <g ref={pupils} fill="#0b0d0c">
        <rect x="2.5" y="7.5" width="2" height="2" />
        <rect x="9.5" y="7.5" width="2" height="2" />
      </g>
    </svg>
  )
}
