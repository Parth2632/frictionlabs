import { useLayoutEffect, useRef } from 'react'
import { animate, stagger } from 'animejs'
import { prefersReducedMotion } from '../motion'

/** Types the words out once, then draws a line under them. Every letter is in the page from the
    start and only hidden, so nothing moves about, and screen readers get the whole phrase. */
export default function Typed({ text }: { text: string }) {
  const root = useRef<HTMLSpanElement>(null)
  useLayoutEffect(() => {
    if (prefersReducedMotion()) return
    const letters = root.current!.querySelectorAll<HTMLElement>('[data-letter]')
    const line = root.current!.querySelector<HTMLElement>('[data-line]')!
    const typing = animate(letters, { opacity: [0, 1], duration: 1, delay: stagger(75, { start: 250 }) })
    const drawing = animate(line, {
      scaleX: [0, 1], duration: 450, delay: 350 + text.length * 75, ease: 'out(3)',
    })
    return () => { typing.revert(); drawing.revert() }
  }, [text])
  return (
    <span ref={root}>
      <span className="sr-only">{text}</span>
      <span aria-hidden="true" className="relative inline-block">
        {[...text].map((c, i) => <span key={i} data-letter>{c}</span>)}
        <span data-line className="absolute -bottom-1 left-0 h-1.5 w-full origin-left rounded-full bg-indigo-500/60" />
      </span>
    </span>
  )
}
