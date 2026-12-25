import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { HELP, type PipTarget } from '../pipHelp'
import PixelBug from './PixelBug'

const HELLO = 'Ask me something, or give me a snack.'

/** A small, still Pip in the corner of the home page. Pressing him opens a panel right there, so
    nobody is thrown back up the page. He only hides while a field is in use. */
export default function FollowPip({ onGo }: { onGo: (to: PipTarget) => void }) {
  const [open, setOpen] = useState(false)
  const [typing, setTyping] = useState(false)
  const [help, setHelp] = useState<(typeof HELP)[number] | null>(null)
  const [line, setLine] = useState(HELLO)
  const [chomp, setChomp] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const chewing = useRef<number[]>([])

  useEffect(() => {
    const focus = () => setTyping(!!document.activeElement?.matches('input, textarea, select'))
    const blur = () => setTimeout(focus) // after focus has landed wherever it is going
    const pending = chewing.current
    document.addEventListener('focusin', focus)
    document.addEventListener('focusout', blur)
    return () => {
      document.removeEventListener('focusin', focus)
      document.removeEventListener('focusout', blur)
      pending.forEach(clearTimeout)
    }
  }, [])

  // Pressing anywhere else, or Escape, puts the panel away.
  useEffect(() => {
    if (!open) return
    const outside = (e: PointerEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false) }
    const escape = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      setOpen(false)
      root.current?.querySelector<HTMLButtonElement>('[aria-expanded]')?.focus()
    }
    document.addEventListener('pointerdown', outside)
    document.addEventListener('keydown', escape)
    return () => { document.removeEventListener('pointerdown', outside); document.removeEventListener('keydown', escape) }
  }, [open])

  function feed() {
    setHelp(null)
    setLine('Nom. Thank you.')
    for (let i = 0; i < 8; i++) chewing.current.push(window.setTimeout(() => setChomp(i % 2 === 0), i * 140))
  }

  if (typing) return null
  const chip = 'rounded-full border border-slate-200 px-3 py-1 text-slate-600 hover:border-indigo-300 hover:text-slate-800'
  // Outside the page's own boxes, so that "fixed" means fixed to the window.
  return createPortal(
    <div ref={root} className="fixed bottom-2 right-1 z-20 flex flex-col items-end gap-2">
      {open && (
        <div role="dialog" aria-label="Pip" className="w-72 max-w-[calc(100vw-1rem)] rounded-2xl border border-slate-200 bg-white p-4 text-sm shadow-xl shadow-black/60">
          <div className="flex items-end justify-between">
            <PixelBug width={72} chomp={chomp} />
            <button type="button" aria-label="Close" onClick={() => setOpen(false)} className="self-start px-2 text-lg text-slate-500 hover:text-slate-800">×</button>
          </div>
          <p aria-live="polite" className="mt-3 text-slate-700">{help ? help.say : line}</p>
          {help && (
            <button type="button" onClick={() => { setOpen(false); onGo(help.to) }} className="mt-1 font-semibold text-indigo-600 hover:underline">
              {help.act} →
            </button>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            {HELP.map((h) => <button key={h.ask} type="button" onClick={() => setHelp(h)} className={chip}>{h.ask}</button>)}
            <button type="button" onClick={feed} className={chip}>Feed me</button>
          </div>
        </div>
      )}
      <button type="button" aria-label="Pip. Press for help." aria-expanded={open} title="Pip" onClick={() => setOpen(!open)}
        className="grid h-10 w-10 cursor-pointer place-items-center rounded-full border border-slate-200 bg-white/80 opacity-80 transition-opacity hover:opacity-100 focus-visible:opacity-100">
        <PixelBug width={28} />
      </button>
    </div>, document.body)
}
