import { useEffect, useRef, useState } from 'react'
import { animate } from 'animejs'
import { isStuck, type Click } from '../stuck'
import { prefersReducedMotion } from '../motion'
import PixelBug from './PixelBug'

// Clicking these does something. data-dead marks one that is broken on purpose.
const WORKS = 'a, button, input, textarea, select, label, summary, [role="button"]'

/** Pip notices when the visitor keeps clicking something that does nothing, which is one of the
    things the app looks for, and turns up beside the spot. It is placed on the page, not the
    window, so it scrolls away like anything else. Nothing is recorded or sent. */
export default function StuckSpy() {
  const [spot, setSpot] = useState<{ x: number; y: number } | null>(null)
  const box = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let clicks: Click[] = []
    let quietUntil = 0
    let hide = 0
    const watch = (e: MouseEvent) => {
      const target = e.target as Element
      const dead = target.closest('[data-dead]') || !target.closest(WORKS)
      // Selecting words by clicking is not being stuck.
      if (!e.detail || !dead || window.getSelection()?.toString()) { clicks = []; return }
      clicks = [...clicks.slice(-2), { x: e.pageX, y: e.pageY, at: e.timeStamp }]
      if (!isStuck(clicks) || e.timeStamp < quietUntil) return
      quietUntil = e.timeStamp + 15000 // once is charming, every time is not
      setSpot({ x: e.pageX, y: e.pageY })
      clearTimeout(hide)
      hide = window.setTimeout(() => setSpot(null), 4000)
    }
    document.addEventListener('click', watch, true)
    return () => { document.removeEventListener('click', watch, true); clearTimeout(hide) }
  }, [])

  useEffect(() => {
    if (!spot || prefersReducedMotion()) return
    const run = animate(box.current!, { opacity: [0, 1], translateX: [70, 0], duration: 500, ease: 'out(3)' })
    return () => { run.revert() }
  }, [spot])

  const width = 230
  return (
    <div role="status">
      {spot && (
        <div ref={box} className="pointer-events-none absolute z-20 flex flex-col items-center gap-1"
          style={{ width, left: Math.max(8, Math.min(spot.x - width / 2, document.documentElement.clientWidth - width - 8)), top: spot.y + 14 }}>
          <span className="scale-x-[-1]"><PixelBug width={56} /></span>
          <p className="rounded-lg border border-indigo-500 bg-white px-3 py-2 text-center text-xs text-slate-800 shadow-xl shadow-black/60">
            Stuck? Clicking with no answer is exactly what I look for.
          </p>
        </div>
      )}
    </div>
  )
}
