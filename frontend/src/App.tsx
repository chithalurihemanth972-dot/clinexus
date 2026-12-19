import { useEffect, useState } from 'react'
import type { Role } from './api'
import { ROLE_ORDER, ROLE_PAGES, type Route } from './roles'
import { Accuracy } from './views/Accuracy'
import { AccessLog } from './views/AccessLog'
import { Landing } from './views/Landing'
import { Workspace } from './views/Workspace'

const ROLE_KEY = 'clinexus.role'
const storedRole = (): Role | null => {
  const r = sessionStorage.getItem(ROLE_KEY)
  return ROLE_ORDER.includes(r as Role) ? (r as Role) : null
}

function routeFromHash(): Route {
  const h = window.location.hash.replace('#/', '')
  return h === 'patients' || h === 'accuracy' || h === 'audit' ? h : 'home'
}

export const go = (r: Route) => { window.location.hash = r === 'home' ? '' : `#/${r}` }
const TITLES: Record<Exclude<Route, 'home' | 'patients'>, string> = { accuracy: 'Accuracy', audit: 'Access log' }

const Icon = {
  patients: <path d="M8 8.5a3 3 0 1 1 6 0 3 3 0 0 1-6 0Zm-3 9c0-2.5 2.7-4 6-4s6 1.5 6 4M17 9.5a2.5 2.5 0 1 1 0 5" />,
  audit: <path d="M7 4h8l3 3v13H7zM15 4v3h3M10 11h5M10 15h5" />,
  accuracy: <path d="M5 18V9m5 9V5m5 13v-7m5 7H3.5M16.5 5.5l1.7 1.7 3-3.2" />,
  home: <path d="M4 11.5 12 5l8 6.5M6.5 10v8h11v-8" />,
}

export default function App() {
  const [route, setRoute] = useState<Route>(routeFromHash)
  const [role, setRoleState] = useState<Role | null>(storedRole)
  const [code, setCode] = useState('CLX-P01')
  const setRole = (r: Role) => { sessionStorage.setItem(ROLE_KEY, r); setRoleState(r) }

  useEffect(() => {
    const on = () => setRoute(routeFromHash())
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])

  const page = role ? ROLE_PAGES[role] : null
  const allowed = route === 'home' ? true : route === 'accuracy' ? true : !!page && page.nav.includes(route)
  useEffect(() => { if (route !== 'home' && !allowed) go(role ? 'patients' : 'home') }, [route, allowed, role])

  if (route === 'home' || !allowed) {
    return <Landing onEnter={(r) => { setRole(r); go('patients') }} />
  }

  const nav: Route[] = page ? page.nav : ['accuracy']
  const title = route === 'patients' ? (page?.title ?? '') : TITLES[route as 'accuracy' | 'audit']

  return (
    <div className={`shell${role ? ` r-${role}` : ''}`}>
      <nav className="rail" aria-label="Main">
        <button className="rail-logo" onClick={() => go('home')} aria-label="CLINEXUS home">
          <svg viewBox="0 0 32 32" aria-hidden><path d="M7 16h5l2.5-6 3.5 12 2.5-6H26" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" /></svg>
        </button>
        {nav.map((r) => (
          <button key={r} className={`rail-item${route === r ? ' on' : ''}`} onClick={() => go(r)} aria-current={route === r ? 'page' : undefined}>
            <svg viewBox="0 0 24 24" aria-hidden fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">{Icon[r as 'patients' | 'accuracy' | 'audit']}</svg>
            <span>{r === 'patients' ? (role === 'patient' ? 'My record' : 'Patients') : r === 'accuracy' ? 'Accuracy' : 'Access log'}</span>
          </button>
        ))}
        <button className="rail-item rail-bottom" onClick={() => go('home')}>
          <svg viewBox="0 0 24 24" aria-hidden fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">{Icon.home}</svg>
          <span>Home</span>
        </button>
      </nav>

      <div className="stage">
        <header className="appbar">
          <h1 className="appbar-title">{title}</h1>
          <div className="role-chip" title="The role is chosen on the home page. It shows a role view; it is not a sign-in.">
            {role ? (
              <>
                <span className={`role-dot r-${role}`} aria-hidden />
                <span>Viewing as <b>{page?.label}</b></span>
                <button className="link" onClick={() => go('home')}>Change role</button>
              </>
            ) : <button className="link" onClick={() => go('home')}>Choose a role</button>}
          </div>
        </header>
        {route === 'patients' && role && <Workspace role={role} code={code} setCode={setCode} />}
        {route === 'accuracy' && <Accuracy />}
        {route === 'audit' && <AccessLog />}
      </div>
    </div>
  )
}
