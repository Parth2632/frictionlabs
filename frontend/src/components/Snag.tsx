import { useEffect, useRef, useState } from 'react'
import { animate } from 'animejs'
import { prefersReducedMotion } from '../motion'

const COLOURS = ['#5fd3ac', '#83e3c3', '#ff9d7c', '#e8c878']

/** Snag, the FrictionLabs mascot. It only moves when the visitor does: its eyes follow the
    pointer, and a poke makes it hop and throw sparks. */
export default function Snag() {
  const body = useRef<SVGSVGElement>(null)
  const pupils = useRef<SVGGElement>(null)
  const sparks = useRef<HTMLSpanElement>(null)
  const times = useRef<number[]>([])
  const [line, setLine] = useState('Hi, I’m Snag. Poke me.')

  useEffect(() => {
    if (prefersReducedMotion()) return
    const look = (e: PointerEvent) => {
      const box = body.current!.getBoundingClientRect()
      const dx = e.clientX - (box.left + box.width / 2)
      const dy = e.clientY - (box.top + box.height / 2)
      const reach = Math.min(1, Math.hypot(dx, dy) / 200) * 5
      const angle = Math.atan2(dy, dx)
      pupils.current!.style.transform = `translate(${Math.cos(angle) * reach}px, ${Math.sin(angle) * reach}px)`
    }
    window.addEventListener('pointermove', look, { passive: true })
    return () => window.removeEventListener('pointermove', look)
  }, [])

  function poke() {
    const now = Date.now()
    times.current = [...times.current.filter((t) => now - t < 2000), now]
    const count = times.current.length
    setLine(count >= 3 ? 'Three fast clicks? On a real site that is often someone stuck.'
      : count === 2 ? 'Again? I heard you the first time.'
      : 'Boop. See, a button that answers.')
    if (prefersReducedMotion()) return
    animate(body.current!, { translateY: [0, -18, 0], scaleY: [0.86, 1.08, 1], duration: 420, ease: 'out(3)' })
    for (let i = 0; i < 16; i++) {
      const spark = document.createElement('i')
      spark.className = 'absolute left-0 top-0 h-2 w-2 rounded-full'
      spark.style.background = COLOURS[i % COLOURS.length]
      sparks.current!.append(spark)
      const angle = (i / 16) * Math.PI * 2 + Math.random() * 0.4
      const far = 70 + Math.random() * 60
      animate(spark, {
        translateX: [0, Math.cos(angle) * far], translateY: [0, Math.sin(angle) * far],
        opacity: [1, 0], scale: [1, 0.3], duration: 550 + Math.random() * 250, ease: 'out(3)',
        onComplete: () => spark.remove(),
      })
    }
  }

  return (
    <div className="flex flex-col items-center">
      <button type="button" onClick={poke} aria-label="Poke Snag, the FrictionLabs mascot"
        className="relative rounded-full">
        <span ref={sparks} aria-hidden="true" className="pointer-events-none absolute left-1/2 top-1/2" />
        <svg ref={body} viewBox="0 0 120 110" width="112" height="103" aria-hidden="true" className="origin-bottom">
          <path d="M60 24c0-9 5-14 13-14" fill="none" stroke="#5fd3ac" strokeWidth="5" strokeLinecap="round" />
          <circle cx="78" cy="10" r="6" fill="#ff9d7c" />
          <path d="M60 22c31 0 48 24 48 52 0 22-19 32-48 32S12 96 12 74c0-28 17-52 48-52Z" fill="#5fd3ac" />
          <circle cx="42" cy="66" r="13" fill="#eef2f0" />
          <circle cx="78" cy="66" r="13" fill="#eef2f0" />
          <g ref={pupils}>
            <circle cx="42" cy="66" r="6" fill="#0b0d0c" />
            <circle cx="78" cy="66" r="6" fill="#0b0d0c" />
          </g>
          <path d="M52 88q8 6 16 0" fill="none" stroke="#0b0d0c" strokeWidth="4" strokeLinecap="round" />
        </svg>
      </button>
      <p aria-live="polite" className="mt-2 min-h-6 text-sm text-slate-500">{line}</p>
    </div>
  )
}
