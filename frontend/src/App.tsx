import { useEffect, useState } from 'react'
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

export default function App() {
  const { parts, query } = useRoute()
  let page = <NewTest />
  if (parts[0] === 'projects' && parts[1]) {
    page = <ProjectPage key={parts[1]} id={Number(parts[1])} initialGoal={query.get('goal') ?? ''} />
  } else if (parts[0] === 'runs' && parts[1]) {
    page = <RunPage key={parts[1]} id={Number(parts[1])} />
  }
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-10 border-b border-slate-200 bg-slate-50/95">
        <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-6 py-3">
          <a href="#/" className="flex items-center gap-2 text-base font-semibold">
            <span className="h-3 w-3 rounded-full bg-indigo-500" aria-hidden="true" />
            FrictionLabs
          </a>
          <nav className="flex items-center gap-5 text-sm text-slate-600">
            <a href="#/" className="hover:text-slate-900">New test</a>
            <a href="https://github.com/Parth2632/frictionlabs" target="_blank" rel="noreferrer"
              className="hover:text-slate-900">GitHub</a>
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-6 py-8">{page}</main>
    </div>
  )
}
