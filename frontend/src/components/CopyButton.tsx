import { useState } from 'react'

/** Puts text on the clipboard and says whether that worked. */
export default function CopyButton({ label, text }: { label: string; text: () => string }) {
  const [said, setSaid] = useState<string | null>(null)
  async function copy() {
    try {
      await navigator.clipboard.writeText(text())
      setSaid('Copied ✓')
    } catch {
      setSaid('Could not copy')
    }
    setTimeout(() => setSaid(null), 1800)
  }
  return (
    <button type="button" onClick={copy} aria-live="polite"
      className="rounded-full border border-slate-300 px-3 py-2.5 text-xs sm:py-1 font-medium text-slate-600 transition hover:border-indigo-400 hover:text-slate-900 active:scale-95">
      {said ?? label}
    </button>
  )
}
