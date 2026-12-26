import { useLayoutEffect, useRef } from 'react'
import { animate } from 'animejs'
import { prefersReducedMotion } from '../motion'

/** Counts a whole number up from zero. Anything else ("0/2", "4.5") is shown as it is. */
export default function CountUp({ value }: { value: string }) {
  const el = useRef<HTMLSpanElement>(null)
  // The span has no React children: the text is only ever written here, so the two cannot disagree.
  useLayoutEffect(() => {
    const node = el.current
    if (!node) return
    node.textContent = value
    if (!/^\d+$/.test(value) || prefersReducedMotion()) return
    const counter = { n: 0 }
    const run = animate(counter, {
      n: Number(value), duration: 500, ease: 'out(3)',
      onUpdate: () => { node.textContent = String(Math.round(counter.n)) },
    })
    return () => { run.cancel() }
  }, [value])
  return <span ref={el} />
}
