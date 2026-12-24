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
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-x-4 gap-y-1 px-6 py-4">
          <a href="#/" className="flex items-center gap-2 text-lg font-semibold tracking-tight">
            <span aria-hidden className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-600 to-sky-500 text-sm font-bold text-[#fff]">FL</span>
            FrictionLabs
          </a>
          <span className="text-sm text-slate-500">AI personas that test your site like real users</span>
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-6 py-8">{page}</main>
    </div>
  )
}
