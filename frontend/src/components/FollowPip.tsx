import { useEffect, useRef, useState, type RefObject } from 'react'
import { createPortal } from 'react-dom'
import { prefersReducedMotion } from '../motion'
import PixelBug from './PixelBug'

const WIDTH = 44

/** A tiny Pip that keeps the visitor company once his home has scrolled away. He only walks
    while the page is scrolling, hides while a field is in use, and takes them home when clicked. */
export default function FollowPip({ home }: { home: RefObject<HTMLElement | null> }) {
  const [away, setAway] = useState(false)
  const [typing, setTyping] = useState(false)
  const [step, setStep] = useState({ pose: 0, facing: 1 })
  const bug = useRef<HTMLButtonElement>(null)
  const last = useRef(0)
  const walked = useRef(0)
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

  // Where he stands shows how far down the page the visitor is.
  useEffect(() => {
    if (!shown) return
    const walk = () => {
      const room = document.documentElement.clientWidth - WIDTH - 16
      const start = home.current!.getBoundingClientRect().bottom + window.scrollY
      const end = document.documentElement.scrollHeight - window.innerHeight
      const along = prefersReducedMotion() ? 1 : Math.max(0, Math.min(1, (window.scrollY - start) / Math.max(1, end - start)))
      const x = 8 + along * room
      const moved = x - last.current
      last.current = x
      bug.current!.style.transform = `translateX(${x}px)`
      // Never sit on something the visitor might want to press.
      const me = bug.current!.getBoundingClientRect()
      const covering = [...document.querySelectorAll('main a, main button, main input, main textarea, main select, main label, main summary')]
        .some((el) => {
          const r = el.getBoundingClientRect()
          return r.width > 0 && r.left < me.right && r.right > me.left && r.top < me.bottom && r.bottom > me.top
        })
      bug.current!.style.visibility = covering ? 'hidden' : 'visible'
      if (prefersReducedMotion() || !moved) return
      walked.current += Math.abs(moved)
      setStep({ pose: Math.floor(walked.current / 5) % 2, facing: moved > 0 ? 1 : -1 })
    }
    walk()
    window.addEventListener('scroll', walk, { passive: true })
    window.addEventListener('resize', walk)
    return () => { window.removeEventListener('scroll', walk); window.removeEventListener('resize', walk) }
  }, [shown, home])

  if (!shown) return null
  // Outside the page's own boxes, so that "fixed" means fixed to the window.
  return createPortal(
    <button ref={bug} type="button" aria-label="Pip is following you. Press to go back to him."
      title="Take me home" onClick={() => home.current!.scrollIntoView({ block: 'center', behavior: prefersReducedMotion() ? 'auto' : 'smooth' })}
      className="fixed bottom-1 left-0 z-20 cursor-pointer">
      <span className="block" style={{ transform: `scaleX(${step.facing})` }}>
        <PixelBug width={WIDTH} pose={step.pose} />
      </span>
    </button>, document.body)
}
