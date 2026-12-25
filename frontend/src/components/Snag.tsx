import { useEffect, useRef, useState } from 'react'
import { animate } from 'animejs'
import { prefersReducedMotion } from '../motion'
import PixelSnag from './PixelSnag'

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
      // Pixel eyes look in whole steps: half a pixel either side of centre.
      const step = (d: number) => (Math.abs(d) < 40 ? 0 : Math.sign(d) * 0.5)
      const x = step(e.clientX - (box.left + box.width / 2))
      const y = step(e.clientY - (box.top + box.height / 2))
      pupils.current!.style.transform = `translate(${x}px, ${y}px)`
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
      spark.className = 'absolute left-0 top-0 h-2 w-2'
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
        <PixelSnag ref={body} pupils={pupils} size={112} />
      </button>
      <p aria-live="polite" className="mt-2 min-h-6 text-sm text-slate-500">{line}</p>
    </div>
  )
}
