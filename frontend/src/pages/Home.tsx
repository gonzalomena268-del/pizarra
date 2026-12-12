import { Link } from 'react-router-dom'
import { cap, dayRange, num, pct, qs, useApi } from '../lib'
import { AddBtn, Comp, Empty, Ev, Fresh, Icon, Load, MatchRow, Panel } from '../ui'
import { useMe } from '../App'

const BIG = ['SP1', 'E0', 'UCL', 'I1', 'D1', 'F1', 'UEL', 'SP2']
export default function Home() {
  const { me } = useMe(); const S = me.settings; const d = dayRange(0)
  const q = useApi('/matches' + qs({ start: d.start, end: d.end }), 60000)
  const nx = useApi('/matches' + qs({ start: dayRange(1).start, end: dayRange(4).start }))
  const rk = useApi('/ranking' + qs({ start: d.start, end: d.end }))
  const pf = useApi('/performance')
  const order = [...S.fav_comps, ...BIG]
  const rank = (m: any) => (S.fav_teams.includes(m.home.id) || S.fav_teams.includes(m.away.id) ? -100 : 0) + (order.indexOf(m.comp.code) + 1 || 99)
  return <Load q={q} text="Cargando la jornada">{(r: any) => {
    const live = r.items.filter((m: any) => m.status === 'live'), todo = r.items.filter((m: any) => m.status === 'scheduled'), ok = todo.filter((m: any) => m.p)
    const top = [...todo].sort((a, b) => rank(a) - rank(b) || a.kickoff.localeCompare(b.kickoff)).slice(0, 8)
    const next = [...(nx.data?.items || [])].sort((a: any, b: any) => rank(a) - rank(b) || a.kickoff.localeCompare(b.kickoff)).slice(0, 6)
    return <>
      <header className="mb-6"><h1>{cap(d.date.toLocaleDateString('es-ES', { weekday: 'long', day: 'numeric', month: 'long' }))}</h1>
        <p className="text-soft mt-1.5 text-[17px]">{r.items.length ? <>{r.items.length} partidos hoy{live.length ? `, ${live.length} en juego` : ''}. Quedan {todo.length} por empezar y {ok.length} tienen datos suficientes para analizarlos.</> : 'Hoy no hay partidos en las competiciones que sigues.'}</p></header>
      <Hours items={r.items} />
      <div className="grid grid-cols-1 lg:grid-cols-[1fr_24rem] gap-5 mt-5 items-start">
        <div className="space-y-5 min-w-0">
          {live.length > 0 && <Panel className="!p-2"><h2 className="px-3 pt-2 pb-1">En juego</h2>{live.map((m: any) => <MatchRow key={m.id} m={m} />)}</Panel>}
          <Panel className="!p-2"><div className="flex items-center justify-between px-3 pt-2 pb-1"><h2>Próximos de hoy</h2><Link to="/partidos" className="text-sm text-grass min-h-9 flex items-center">Ver todos</Link></div>{top.length ? top.map((m: any) => <MatchRow key={m.id} m={m} />) : <Empty title="No quedan partidos hoy">Consulta los de mañana en el calendario.</Empty>}</Panel>
          {next.length > 0 && <Panel className="!p-2"><div className="flex items-center justify-between px-3 pt-2 pb-1"><h2>Próximos días</h2><Link to="/partidos?d=1" className="text-sm text-grass min-h-9 flex items-center">Calendario</Link></div>{next.map((m: any) => <MatchRow key={m.id} m={m} showDay />)}</Panel>}
        </div>
        <div className="space-y-5">
          <Panel><div className="flex items-center justify-between mb-2"><h2>Mejores oportunidades</h2><Link to="/oportunidades" className="text-sm text-grass min-h-9 flex items-center">Las 10</Link></div>
            <Load q={rk}>{(k: any) => k.items.length ? <ol className="divide-y divide-line">{k.items.slice(0, 5).map((x: any) => <li key={x.match.id} className="py-2.5 flex items-center gap-3"><Link to={'/partido/' + x.match.id} className="min-w-0 flex-1"><div className="font-medium leading-snug">{x.label}</div><div className="text-sm text-mute truncate">{x.match.home.name} - {x.match.away.name}</div><div className="text-sm num text-soft mt-0.5">{pct(x.prob)} a cuota {num(x.odds)}, valor <Ev v={x.ev} /></div></Link><AddBtn x={x} m={x.match} small /></li>)}</ol> : <p className="text-mute">Ninguna selección con cuota real cumple hoy tus criterios.</p>}</Load></Panel>
          <nav className="grid grid-cols-2 gap-2" aria-label="Accesos rápidos">{[['/analisis', 'Analizar partidos', 'lens'], ['/combinadas', 'Crear combinada', 'link'], ['/cuotas', 'Comparar cuotas', 'scale'], ['/estadisticas', 'Clasificaciones', 'bars']].map(([p, t, i]) => <Link key={p} to={p} className="bg-panel hover:bg-raise rounded-xl p-3.5 flex items-center gap-2.5 min-h-14"><Icon n={i} className="text-grass" />{t}</Link>)}</nav>
          <Panel><h2 className="mb-1">Seguimiento en directo del modelo</h2>{pf.data?.total.n ? <p className="text-soft">{pf.data.total.won} aciertos de {pf.data.total.n} pronósticos cerrados ({pct(pf.data.total.hit, 1)}); se esperaba un {pct(pf.data.total.expected, 1)}. <Link className="underline" to="/historial">Ver historial</Link></p> : <p className="text-mute">{pf.data?.pending ? `${pf.data.pending} pronósticos registrados, a la espera de resultado.` : 'Los pronósticos se registran solos antes de cada partido.'} <Link className="underline" to="/historial?v=fiabilidad">Ver la evaluación histórica</Link></p>}</Panel>
        </div>
      </div>
      <Fresh s={r.sources} />
    </>
  }}</Load>
}

/** La jornada de un vistazo: cuántos partidos empiezan a cada hora y en qué punto del día estamos. */
function Hours({ items }: any) {
  if (items.length < 2) return null
  const by: any = {}; items.forEach((m: any) => { const h = new Date(m.kickoff).getHours(); (by[h] ||= []).push(m) })
  const hs = Object.keys(by).map(Number), a = Math.min(...hs), b = Math.max(...hs, a + 1), mx = Math.max(...hs.map(h => by[h].length)), now = new Date().getHours()
  return <Panel><h2 className="mb-3">Inicio de los partidos por hora</h2><div className="flex items-end gap-1 h-24" role="img" aria-label={hs.map(h => `${h} h: ${by[h].length}`).join(', ')}>{Array.from({ length: b - a + 1 }, (_, i) => a + i).map(h => { const l = by[h] || []; return <div key={h} className="flex-1 flex flex-col items-center justify-end h-full" title={`${h}:00, ${l.length} partidos`}><span className="num text-[12px] text-soft">{l.length || ''}</span><span className={`w-full max-w-6 rounded-t ${h < now ? 'bg-draw' : 'bg-pitch'}`} style={{ height: (l.length / mx) * 60 + '%' }} /><span className={`num text-[12px] mt-1 ${h === now ? 'text-grass font-semibold' : 'text-mute'}`}>{h}h</span></div> })}</div></Panel>
}
