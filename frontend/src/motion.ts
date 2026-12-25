import { useEffect, useRef } from 'react'
import { animate, createScope, stagger } from 'animejs'

export const prefersReducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

/** Fades elements marked data-reveal up into place, one after another, when they first appear.
    Each element is animated once, so a list that grows only animates what is new. Nothing is
    hidden by CSS: if this never runs, the page is simply still. */
export function useReveal<T extends HTMLElement = HTMLDivElement>(dependency: unknown = null) {
  const root = useRef<T>(null)
  const seen = useRef(new WeakSet<Element>())
  useEffect(() => {
    if (!root.current || prefersReducedMotion()) return
    const fresh = [...root.current.querySelectorAll('[data-reveal]')].filter((el) => !seen.current.has(el))
    if (!fresh.length) return
    fresh.forEach((el) => seen.current.add(el))
    const scope = createScope({ root }).add(() => {
      animate(fresh, { opacity: [0, 1], translateY: [16, 0], duration: 420, delay: stagger(60), ease: 'out(3)' })
    })
    return () => {
      scope.revert()
      fresh.forEach((el) => seen.current.delete(el))
    }
  }, [dependency])
  return root
}
