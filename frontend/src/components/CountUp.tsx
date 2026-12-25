import { useEffect, useRef } from 'react'
import { animate } from 'animejs'
import { prefersReducedMotion } from '../motion'

/** Counts a whole number up from zero. Anything else ("0/2", "4.5") is shown as it is. */
export default function CountUp({ value }: { value: string }) {
  const el = useRef<HTMLSpanElement>(null)
  useEffect(() => {
    const node = el.current
    if (!node || !/^\d+$/.test(value) || prefersReducedMotion()) return
    const counter = { n: 0 }
    const run = animate(counter, {
      n: Number(value), duration: 500, ease: 'out(3)',
      onUpdate: () => { node.textContent = String(Math.round(counter.n)) },
    })
    return () => { run.cancel(); node.textContent = value }
  }, [value])
  return <span ref={el}>{value}</span>
}
