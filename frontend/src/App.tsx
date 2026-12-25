import { useEffect, useState } from 'react'
import NotFound from './components/NotFound'
import NewTest from './pages/NewTest'
import ProjectPage from './pages/ProjectPage'
import RunPage from './pages/RunPage'

// Tiny hash router: #/ , #/projects/3?goal=... , #/runs/7. No dependency needed for 3 pages.
function useRoute() {
  const [hash, setHash] = useState(window.location.hash || '#/')
  useEffect(() => {
    const on = () => setHash(window.location.hash || '#/')
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  const [path, query = ''] = hash.slice(1).split('?')
  return { parts: path.split('/').filter(Boolean), query: new URLSearchParams(query) }
}

import PixelBug from './components/PixelBug'
import StuckSpy from './components/StuckSpy'

export default function App() {
  const { parts, query } = useRoute()
  const id = /^\d+$/.test(parts[1] ?? '') ? Number(parts[1]) : null
  let page = parts.length ? <NotFound /> : <NewTest />
  if (parts[0] === 'projects' && id !== null) {
    page = <ProjectPage key={id} id={id} initialGoal={query.get('goal') ?? ''} />
  } else if (parts[0] === 'runs' && id !== null) {
    page = <RunPage key={id} id={id} />
  }
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-10 border-b border-slate-200 bg-slate-50/95">
        <div className="mx-auto flex max-w-[96rem] items-center justify-between gap-4 px-6 py-3.5 lg:px-10">
          <a href="#/" className="flex items-center gap-2 text-base font-semibold">
            <PixelBug width={36} />
            <span className="font-display text-lg tracking-tight">Friction<span className="text-indigo-500">Labs</span></span>
          </a>
          <nav className="flex items-center gap-5 text-sm text-slate-600">
            <a href="#/" className="hover:text-slate-900">New test</a>
            <a href="https://github.com/Parth2632/frictionlabs" target="_blank" rel="noreferrer"
              className="hover:text-slate-900">GitHub</a>
          </nav>
        </div>
      </header>
      <StuckSpy />
      <main className="mx-auto max-w-[96rem] px-6 py-8 lg:px-10">{page}</main>
    </div>
  )
}
