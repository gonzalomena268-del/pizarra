import { createContext, useContext, useEffect, useRef, useState } from 'react'
import { Link, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { api, clearMemo, stamp, STATIC } from './lib'
import { SlipBar, SlipPanel, SlipProvider } from './slip'
import { Btn, Crest, Empty, Icon, Loading, Safe, When } from './ui'
import Auth from './pages/Auth'
import Home from './pages/Home'
import Matches from './pages/Matches'
import Analysis from './pages/Analysis'
import Match from './pages/Match'
import { Best, Singles } from './pages/Picks'
import Combos from './pages/Combos'
import Builder, { BuilderList } from './pages/Builder'
import Odds from './pages/Odds'
import Stats, { TeamPage } from './pages/Stats'
import History from './pages/History'
import Config from './pages/Config'

const Ctx = createContext<any>(null)
export const useMe = () => useContext(Ctx)
const NAV = [['/', 'Inicio', 'home'], ['/partidos', 'Partidos de hoy', 'cal'], ['/analisis', 'Análisis de partidos', 'lens'], ['/simples', 'Apuestas simples', 'one'], ['/combinadas', 'Combinadas', 'link'], ['/crear', 'Crear apuesta', 'slip'], ['/oportunidades', 'Mejores oportunidades', 'star'], ['/cuotas', 'Comparador de cuotas', 'scale'], ['/estadisticas', 'Estadísticas', 'bars'], ['/historial', 'Historial de pronósticos', 'clock'], ['/configuracion', 'Configuración', 'gear']]
const TABS = [['/', 'Inicio', 'home'], ['/partidos', 'Partidos', 'cal'], ['/crear', 'Crear', 'slip'], ['/combinadas', 'Combinadas', 'link']]

export const Mark = ({ s = 30 }: any) => <svg width={s} height={s} viewBox="0 0 32 32" fill="none" aria-hidden><rect x="1.5" y="1.5" width="29" height="29" rx="7" fill="#1a7d49" /><path d="M8 23V9h6.5a4.8 4.8 0 0 1 0 9.6H8" stroke="#fff" strokeWidth="3" strokeLinejoin="round" /><path d="m20 20 5 5m0-5-5 5" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" /></svg>

function Search({ onDone }: any) {
  const [q, setQ] = useState(''); const [r, set] = useState<any>(null); const nav = useNavigate()
  useEffect(() => { if (q.trim().length < 2) { set(null); return } const t = setTimeout(() => api('/search?q=' + encodeURIComponent(q)).then(set).catch(() => set(null)), 220); return () => clearTimeout(t) }, [q])
  const go = (p: string) => { setQ(''); set(null); nav(p); onDone?.() }
  return <div className="relative flex-1 max-w-xl" onKeyDown={e => e.key === 'Escape' && setQ('')}>
    <Icon n="lens" s={18} className="absolute left-3 top-1/2 -translate-y-1/2 text-mute" />
    <input value={q} onChange={e => setQ(e.target.value)} placeholder="Buscar equipo o partido" aria-label="Buscar equipo o partido" className="w-full min-h-11 rounded-lg bg-panel border border-line pl-10 pr-3 placeholder:text-mute" />
    {r && <div className="absolute z-40 top-12 inset-x-0 bg-raise rounded-xl p-2 shadow-2xl max-h-[70dvh] overflow-y-auto">
      {!r.teams.length && <p className="p-3 text-mute">Ningún equipo coincide con «{q}».</p>}
      {r.teams.map((t: any) => <button key={t.id} onClick={() => go('/equipo/' + t.id)} className="w-full flex items-center gap-3 px-3 min-h-11 rounded-lg hover:bg-line text-left"><Crest t={t} s={22} />{t.name}</button>)}
      {r.matches.length > 0 && <div className="border-t border-line mt-2 pt-2">{r.matches.map((m: any) => <button key={m.id} onClick={() => go('/partido/' + m.id)} className="w-full flex items-center gap-3 px-3 min-h-11 rounded-lg hover:bg-line text-left"><span className="truncate flex-1">{m.home.name} - {m.away.name}</span><When m={m} day /></button>)}</div>}
    </div>}
  </div>
}

function Bell({ me, refresh }: any) {
  const [open, set] = useState(false); const [items, setItems] = useState<any[]>([])
  const show = async () => { set(!open); if (!open) { const d = await api('/notifications').catch(() => ({ items: [] })); setItems(d.items); refresh() } }
  return <div className="relative"><Btn kind="ghost" className="!px-2.5 relative" aria-label={`Avisos${me.unread ? `: ${me.unread} sin leer` : ''}`} aria-expanded={open} onClick={show}><Icon n="bell" />{me.unread > 0 && <span className="absolute top-2 right-2 w-2.5 h-2.5 rounded-full bg-grass ring-2 ring-bg" />}</Btn>
    {open && <div className="absolute right-0 top-12 z-40 w-80 max-w-[90vw] bg-raise rounded-xl p-2 shadow-2xl">{!items.length && <p className="p-3 text-mute">Aquí verás cuándo hay análisis nuevos.</p>}{items.map(n => <Link key={n.id} to={n.link || '/'} onClick={() => set(false)} className="block p-3 rounded-lg hover:bg-line"><div>{n.text}</div><div className="text-[13px] text-mute">{stamp(n.at)}</div></Link>)}</div>}
  </div>
}

function Old() {   // sin servidor: avisa si la actualización automática se ha parado
  const [at, set] = useState('')
  useEffect(() => { const f = () => import('./local').then(l => l.published()).then(set).catch(() => {}); f(); const t = setInterval(f, 300000); return () => clearInterval(t) }, [])
  return at && Date.now() - Date.parse(at) > 9 * 36e5 ? <p role="status" className="mb-4 rounded-xl bg-panel p-4 text-warn">Los datos son del {stamp(at)} y no se han actualizado desde entonces. Compruébalos antes de decidir.</p> : null
}

function Shell() {
  const { me, refresh } = useMe(); const loc = useLocation(); const [more, setMore] = useState(false); const main = useRef<any>(null)
  useEffect(() => { window.scrollTo(0, 0); setMore(false) }, [loc.pathname])
  const link = ({ isActive }: any) => `flex items-center gap-3 px-3 min-h-11 rounded-lg ${isActive ? 'bg-turf text-grass font-medium' : 'text-soft hover:text-ink hover:bg-panel'}`
  return <div className="md:grid md:grid-cols-[15.5rem_1fr] min-h-dvh">
    <aside className="hidden md:flex flex-col gap-0.5 p-4 sticky top-0 h-dvh overflow-y-auto border-r border-line">
      <Link to="/" className="flex items-center gap-2.5 px-2 mb-5 mt-1"><Mark /><span className="wide text-xl font-bold tracking-tight">Pizarra</span></Link>
      <nav aria-label="Principal">{NAV.map(([p, t, i]) => <NavLink key={p} to={p} end={p === '/'} className={link}><Icon n={i} />{t}</NavLink>)}</nav>
    </aside>
    <div className="min-w-0">
      {/* franja de la hora del iPhone: verde para que se lea aunque el sistema la pinte en blanco */}<div aria-hidden className="md:hidden fixed top-0 inset-x-0 z-50 h-[env(safe-area-inset-top)] bg-grass" />
      <div className="sticky top-0 z-20 bg-bg/95 px-4 md:px-8 pt-[calc(.6rem+env(safe-area-inset-top))] pb-2.5 flex items-center gap-2 justify-between"><Link to="/" className="md:hidden" aria-label="Inicio"><Mark s={34} /></Link><Search /><Bell me={me} refresh={refresh} /></div>
      <main ref={main} className="px-4 md:px-8 pt-4 pb-[calc(7rem+env(safe-area-inset-bottom))] md:pb-16 max-w-[84rem]">
        {STATIC && <Old />}
        <Routes>
          <Route path="/" element={<Home />} /><Route path="/partidos" element={<Matches />} /><Route path="/analisis" element={<Analysis />} /><Route path="/partido/:id" element={<Match />} />
          <Route path="/simples" element={<Singles />} /><Route path="/combinadas" element={<Combos />} /><Route path="/crear" element={<BuilderList />} /><Route path="/crear/:id" element={<Builder />} /><Route path="/oportunidades" element={<Best />} /><Route path="/cuotas" element={<Odds />} /><Route path="/cuotas/:id" element={<Odds />} />
          <Route path="/estadisticas" element={<Stats />} /><Route path="/equipo/:id" element={<TeamPage />} /><Route path="/historial" element={<History />} /><Route path="/configuracion" element={<Config />} />
          <Route path="*" element={<Empty title="Esta página no existe"><Link className="underline" to="/">Volver al inicio</Link></Empty>} />
        </Routes>
        <Safe />
      </main>
    </div>
    <nav aria-label="Principal" className="md:hidden fixed z-30 bottom-0 inset-x-0 bg-panel border-t border-line grid grid-cols-5 pb-[env(safe-area-inset-bottom)]">
      {TABS.map(([p, t, i]) => <NavLink key={p} to={p} end={p === '/'} className={({ isActive }) => `flex flex-col items-center justify-center gap-0.5 h-15 text-[12px] ${isActive ? 'text-grass' : 'text-mute'}`}><Icon n={i} s={22} />{t}</NavLink>)}
      <button onClick={() => setMore(true)} aria-expanded={more} className="flex flex-col items-center justify-center gap-0.5 h-15 text-[12px] text-mute"><Icon n="more" s={22} />Más</button>
    </nav>
    {more && <div className="md:hidden fixed inset-0 z-40 bg-ink/45 flex items-end" onClick={() => setMore(false)}><div role="dialog" aria-label="Todas las secciones" className="drawer w-full bg-panel rounded-t-2xl p-3 pb-[calc(1rem+env(safe-area-inset-bottom))]" onClick={e => e.stopPropagation()}>{NAV.map(([p, t, i]) => <NavLink key={p} to={p} end={p === '/'} onClick={() => setMore(false)} className={link}><Icon n={i} />{t}</NavLink>)}</div></div>}
    <SlipBar /><SlipPanel />
  </div>
}

export default function App() {
  const [me, setMe] = useState<any>(undefined); const [cat, setCat] = useState<any>(null); const [st, setSt] = useState<any>(null); const [err, setErr] = useState('')
  const refresh = async () => { try { const u = await api('/me'); setMe(u); setErr('') } catch (e: any) { if (e.status === 401) setMe(null); else setErr(e.message) } }
  useEffect(() => { refresh(); const f = () => { clearMemo(); setMe(null) }; addEventListener('logout', f); return () => removeEventListener('logout', f) }, [])
  useEffect(() => { if (me) api('/catalog').then(setCat).catch(e => setErr(e.message)) }, [me?.id])
  useEffect(() => { let t: any; const f = () => api('/status').then(d => { setSt(d); if (!d.ready) t = setTimeout(f, 3000) }).catch(() => { t = setTimeout(f, 4000) }); f(); return () => clearTimeout(t) }, [me?.id])
  if (err && me === undefined) return <div className="p-6 pt-24"><Empty title="Sin conexión con Pizarra"><p className="mb-4">{err}</p><Btn onClick={refresh}>Reintentar</Btn></Empty></div>
  if (me === undefined || !st) return <Loading />
  if (!me) return <Auth onDone={(u: any) => { clearMemo(); setMe(u) }} status={st} />
  if (!cat) return <Loading />
  if (!st.ready) return <div className="min-h-dvh grid place-items-center p-6"><Empty title="Preparando tus datos"><p role="status">{st.phase}. Esta página se abrirá sola cuando termine.</p>{st.error && <p className="text-miss mt-3">Último error: {st.error}. Se reintentará solo.</p>}</Empty></div>
  return <Ctx.Provider value={{ me, setMe, refresh, cat }}><SlipProvider><Shell /></SlipProvider></Ctx.Provider>
}
