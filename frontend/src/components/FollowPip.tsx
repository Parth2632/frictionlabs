import { useEffect, useRef, useState, type RefObject } from 'react'
import { createPortal } from 'react-dom'
import { prefersReducedMotion } from '../motion'
import PixelBug from './PixelBug'

const WIDTH = 30

/** Once his home has scrolled away, Pip waits as a small, still button in the corner that takes
    the visitor back. It hides while a field is in use and wherever it would cover a control. */
export default function FollowPip({ home }: { home: RefObject<HTMLElement | null> }) {
  const [away, setAway] = useState(false)
  const [typing, setTyping] = useState(false)
  const bug = useRef<HTMLButtonElement>(null)
  const shown = away && !typing

  useEffect(() => {
    // Only once it is above the window: on a small screen it starts out below the fold.
    const check = () => setAway(home.current!.getBoundingClientRect().bottom < 60)
    const focus = () => setTyping(!!document.activeElement?.matches('input, textarea, select'))
    const blur = () => setTimeout(focus) // after focus has landed wherever it is going
    check()
    window.addEventListener('scroll', check, { passive: true })
    document.addEventListener('focusin', focus)
    document.addEventListener('focusout', blur)
    return () => {
      window.removeEventListener('scroll', check)
      document.removeEventListener('focusin', focus)
      document.removeEventListener('focusout', blur)
    }
  }, [home])

  useEffect(() => {
    if (!shown) return
    const dodge = () => {
      const me = bug.current!.getBoundingClientRect()
      const covering = [...document.querySelectorAll('main a, main button, main input, main textarea, main select, main label, main summary')]
        .some((el) => {
          const r = el.getBoundingClientRect()
          return el.checkVisibility() && r.width > 0 && r.left < me.right && r.right > me.left && r.top < me.bottom && r.bottom > me.top
        })
      bug.current!.style.visibility = covering ? 'hidden' : 'visible'
    }
    dodge()
    window.addEventListener('scroll', dodge, { passive: true })
    window.addEventListener('resize', dodge)
    return () => { window.removeEventListener('scroll', dodge); window.removeEventListener('resize', dodge) }
  }, [shown])

  if (!shown) return null
  // Outside the page's own boxes, so that "fixed" means fixed to the window.
  return createPortal(
    <button ref={bug} type="button" aria-label="Pip. Press to go back to him." title="Back to Pip"
      onClick={() => home.current!.scrollIntoView({ block: 'center', behavior: prefersReducedMotion() ? 'auto' : 'smooth' })}
      className="fixed bottom-3 right-3 z-20 grid h-11 w-11 cursor-pointer place-items-center rounded-full border border-slate-200 bg-white/80 opacity-70 transition-opacity hover:opacity-100 focus-visible:opacity-100">
      <PixelBug width={WIDTH} />
    </button>, document.body)
}
