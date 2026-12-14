import { useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, cap, dayRange, dayShort, num, pct, qs, stamp, time, useApi } from '../lib'
import { Btn, Chip, Comp, Crest, Empty, Head, Icon, Input, Load, Note, Panel, price, Seg } from '../ui'
import { useSlip } from '../slip'
import { eleven, MODES, p90, playerRows, propose, samplePlayers, simulate } from '../sim'

const norm = (x: string) => x.normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase()

/** Elegir el partido. */
export function BuilderList() {
  const r = dayRange(0, 8), [q, setQ] = useState(''), api_ = useApi('/matches' + qs({ start: r.start, end: r.end }))
  return <><Head title="Crear apuesta">Elige un partido y combina faltas, tiros, goles, asistencias y tarjetas de sus jugadores con lo que pase en el marcador.</Head>
    <div className="relative max-w-xl mb-5"><Icon n="lens" s={18} className="absolute left-3 top-1/2 -translate-y-1/2 text-mute" /><Input className="!pl-10 !bg-panel !border-transparent" value={q} onChange={(e: any) => setQ(e.target.value)} placeholder="Escribe un equipo" aria-label="Buscar un equipo" /></div>
    <Load q={api_} text="Cargando partidos">{(d: any) => {
      const w = norm(q).trim().split(/\s+|-/).filter(Boolean), xs = d.items.filter((m: any) => m.p && m.status === 'scheduled' && w.every(t => norm(m.home.name + ' ' + m.away.name + ' ' + m.comp.name).includes(t)))
      if (!xs.length) return <Empty title="Ningún partido coincide">Se pueden preparar los partidos de los próximos 8 días de tus competiciones.</Empty>
      const days = new Map<string, any[]>(); for (const m of xs.slice(0, q ? 60 : 40)) { const k = cap(dayShort(m.kickoff)); days.set(k, [...(days.get(k) || []), m]) }
      return <div className="space-y-4">{[...days].map(([k, ms]) => <Panel key={k} className="!p-2"><h2 className="px-2 pt-2 pb-1">{k}</h2>{ms.map(m => <Link key={m.id} to={'/crear/' + m.id} className="grid grid-cols-[3.2rem_1fr_auto] items-center gap-3 px-2 py-2.5 rounded-lg hover:bg-raise"><span className="num text-sm text-soft">{time(m.kickoff)}</span>
        <span className="min-w-0"><span className="flex items-center gap-2"><Crest t={m.home} s={20} /><span className="truncate">{m.home.name}</span></span><span className="flex items-center gap-2 mt-0.5"><Crest t={m.away} s={20} /><span className="truncate">{m.away.name}</span></span></span><span className="flex items-center gap-1.5 text-sm text-mute"><span aria-label={m.comp.name}>{m.comp.flag}</span><Icon n="right" s={17} /></span></Link>)}</Panel>)}
        {xs.length > 40 && !q && <p className="text-mute text-sm">Hay {xs.length} partidos. Escribe un equipo para encontrar el tuyo.</p>}</div>
    }}</Load></>
}

const CATS: any = { faltas: ['Faltas', ['FC', 'FR']], tiros: ['Tiros', ['TI', 'TP']], goles: ['Goles y asistencias', ['GO', 'AS', 'GA']], tarjetas: ['Tarjetas', ['TA', 'CA']], equipo: ['Resultado, goles y córneres', ['1X', 'DC', 'OU', 'BT', 'HG', 'AG', 'CO', 'HC', 'AC']] }
const STATS: any[] = [['FC', 'Faltas cometidas'], ['FR', 'Faltas recibidas'], ['TI', 'Tiros'], ['TP', 'Tiros a puerta'], ['GO', 'Marca'], ['AS', 'Asiste'], ['GA', 'Marca o asiste'], ['TA', 'Tarjeta']]
const catOf = (x: any) => Object.keys(CATS).find(k => CATS[k][1].includes(x.cat || x.market.slice(0, 2)))!
const leg = (x: any, m: any) => ({ match_id: m.id, market: x.market, sel: x.sel, label: x.label, home: m.home.name, away: m.away.name, kickoff: m.kickoff })

export default function Builder() {
  const { id } = useParams(), q = useApi('/builder/' + id, 120000)
  return <Load q={q} text="Preparando los jugadores">{(d: any) => <div key={d.match.id}>
    <header className="mb-5"><Link to="/crear" className="text-sm text-soft hover:text-ink inline-flex items-center gap-1 min-h-9 mb-1"><Icon n="left" s={16} />Elegir otro partido</Link>
      <h1 className="flex flex-wrap items-center gap-x-3 gap-y-1"><span className="inline-flex items-center gap-2"><Crest t={d.match.home} s={30} />{d.match.home.name}</span><span className="text-mute font-normal">contra</span><span className="inline-flex items-center gap-2"><Crest t={d.match.away} s={30} />{d.match.away.name}</span></h1>
      <p className="text-mute mt-1.5 flex flex-wrap gap-x-4"><Comp c={d.match.comp} /><span>{cap(dayShort(d.match.kickoff))}, {time(d.match.kickoff)}</span><Link className="underline" to={'/partido/' + d.match.id}>Ver el análisis del partido</Link></p></header>
    {d.data ? <Work d={d} /> : <Empty title="Este partido no se puede preparar">{d.why_none}</Empty>}
  </div>}</Load>
}

function Work({ d }: any) {
  const b = d.data, m = d.match
  const off = useMemo(() => { const o: any = {}; for (const s of ['home', 'away']) { const st = (d.lineups?.[s]?.players || []).filter((p: any) => p.starter && p.id); o[s] = st.length >= 11 ? new Set(st.map((p: any) => +p.id)) : null } return o }, [d])
  const rows = useMemo(() => playerRows(b, m), [b, m])
  return <div className="space-y-6">
    {off.home && off.away ? <Note>Alineaciones oficiales confirmadas: solo aparecen los titulares.</Note> : <Note>Las alineaciones aún no son oficiales. Las propuestas usan a los jugadores que más han sido titulares, y cada probabilidad supone que el jugador sale de inicio. Vuelve una hora antes del partido para confirmarlo.</Note>}
    <Prices rows={rows} />
    <Ideas d={d} rows={rows} off={off} />
    <Own d={d} rows={rows} off={off} />
    <p className="text-[13px] text-mute">Estadísticas por jugador de ESPN, hasta el {stamp(Math.min(b.squad.home, b.squad.away))}. Tu casa puede contar faltas y tiros con otro proveedor. Ninguna casa publica su cuota de «crear apuesta»: la aproximada junta las de cada selección por separado. Escribe la tuya en el boleto y te dirá si compensa.</p>
  </div>
}

/** De dónde sale el precio y cuánto se queda la casa en los mercados de jugador. */
function Prices({ rows }: any) {
  const bs = [...new Set(rows.map((x: any) => x.est_book).filter(Boolean))] as string[]
  return <Note kind="warn">{bs.length ? <>Cuotas de jugadores de {bs.join(' y ')}.</> : <>Ninguna casa ha publicado todavía las cuotas de los jugadores. Las que llevan «≈» son aproximadas, con el margen habitual.</>} En estos mercados las casas pagan mucho menos de lo que correspondería: de media, entre un 20 y un 50 % menos. En el resultado del partido, alrededor del 5 %.</Note>
}

// ------------------------------------------------------------------ propuestas
function Ideas({ d, rows, off }: any) {
  const [on, setOn] = useState<string[]>(Object.keys(CATS)), [res, set] = useState<any>(null), [n, setN] = useState('0')
  useEffect(() => {
    let ok = true; set(null)
    const t = setTimeout(() => {   // deja pintar la pantalla antes de calcular
      const xi = [...eleven(d.data, 'home', off.home), ...eleven(d.data, 'away', off.away)].map((p: any) => p.id), g = simulate(d.match.id, d.sim, d.meta), pl = samplePlayers(g, d.data, xi, d.sim.mk, d.match.id)
      const xs = [...rows.filter((x: any) => xi.includes(x.player)), ...d.rows].filter((x: any) => on.includes(catOf(x)))
      if (ok) set(Object.fromEntries(Object.keys(MODES).map(k => [k, propose(xs, g, pl, k, +n)])))
    }, 30)
    return () => { ok = false; clearTimeout(t) }
  }, [d, rows, off, on, n])
  return <section><h2 className="text-xl">Combinadas propuestas</h2>
    <div className="flex flex-wrap gap-2 my-3" role="group" aria-label="Qué puede incluir">{Object.entries(CATS).map(([k, [n]]: any) => <Chip key={k} on={on.includes(k)} onClick={() => setOn(s => s.includes(k) ? (s.length > 1 ? s.filter(x => x !== k) : s) : [...s, k])}>{n}</Chip>)}</div>
    <div className="mb-4"><p className="text-sm text-soft mb-2">Cuántas selecciones</p><Seg label="Cuántas selecciones" value={n} onChange={setN} items={[['0', 'Variado'], ...[3, 4, 5, 6, 8, 10, 12].map(v => [String(v), String(v)])]} /></div>
    {(+n >= 6) && <Note kind="warn" className="mb-4">Con tantas selecciones basta que falle una para perderlo todo, y la casa se queda más margen en cada una que añades.</Note>}
    <div className="grid md:grid-cols-2 2xl:grid-cols-4 gap-4 items-start">{Object.entries(MODES).map(([k, c]: any) => <Idea key={k} name={c.name} list={res?.[k]} m={d.match} />)}</div></section>
}
function Idea({ name, list, m }: any) {
  const [i, setI] = useState(0), [r, set] = useState<any>(null), slip = useSlip(), xs = list?.[i % (list.length || 1)]
  useEffect(() => { setI(0) }, [list])
  useEffect(() => { if (!xs) return; let on = true; set(null); api('/combos/evaluate', 'POST', { legs: xs.map((x: any) => ({ match_id: m.id, market: x.market, sel: x.sel })) }).then(v => on && set(v)).catch(() => on && set(null)); return () => { on = false } }, [xs])
  return <Panel className="flex flex-col"><div className="flex items-baseline justify-between gap-3"><h3 className="text-lg">{name}{xs && <span className="block text-sm font-normal text-mute">{xs.length} selecciones</span>}</h3>{xs && <span className="num text-right leading-tight"><b className="wide text-2xl font-semibold">{r ? '≈ ' + num(r.est) : '…'}</b><span className="block text-[12px] text-mute">cuota aproximada</span></span>}</div>
    {!list ? <p className="text-mute py-8 text-center pulse">Buscando…</p> : !xs ? <p className="text-mute py-4">Con lo que has marcado no sale ninguna de este tipo. Activa más opciones arriba o cambia el número de selecciones.</p> : <>
      <p className="text-sm text-mute num">{r ? <>Aciertas el <b className="text-ink font-semibold">{pct(r.prob, r.prob < .1 ? 1 : 0)}</b> de las veces. Solo compensaría si te pagaran {num(r.fair)} o más.</> : 'Calculando…'}</p>
      <ul className="divide-y divide-line my-2">{xs.map((x: any) => <li key={x.market + x.sel} className="py-2 flex justify-between gap-3"><span>{x.label}</span><span className="num text-right shrink-0">{price(x)}<span className="block text-[13px] text-mute">{pct(x.prob)}</span></span></li>)}</ul>
      <div className="flex gap-2 mt-auto pt-1"><Btn kind="main" className="flex-1" onClick={() => { slip.set(xs.map((x: any) => leg(x, m))); slip.setOpen(true) }}>Usar esta</Btn>{list.length > 1 && <Btn onClick={() => setI(i + 1)}>Otra</Btn>}</div></>}
  </Panel>
}

// ------------------------------------------------------------------ a tu gusto
function Own({ d, rows, off }: any) {
  const b = d.data, m = d.match, slip = useSlip(), [tab, setTab] = useState('home'), [st, setSt] = useState('FC')
  const has = (x: any) => slip.legs.some((l: any) => l.match_id === m.id && l.market === x.market && l.sel === x.sel)
  const tap = (x: any) => {     // una sola línea por jugador y estadística
    const same = x.player ? (l: any) => l.match_id === m.id && l.market.startsWith(`J${x.player}.${x.cat}`) : (l: any) => l.match_id === m.id && l.market === x.market
    slip.set((v: any[]) => has(x) ? v.filter(l => !same(l)) : [...v.filter(l => !same(l)), leg(x, m)].slice(-20))
  }
  const ps = tab === 'team' ? [] : b.players.filter((p: any) => p.side === tab && (!off[tab] || off[tab].has(p.id))).map((p: any) => ({ p, xs: rows.filter((x: any) => x.player === p.id && x.cat === st) })).sort((a: any, z: any) => off[tab] ? z.xs[0].prob - a.xs[0].prob : +(z.p.starts / z.p.of >= .5) - +(a.p.starts / a.p.of >= .5) || z.xs[0].prob - a.xs[0].prob)
  const none = off[tab] ? d.lineups[tab].players.filter((p: any) => p.starter && !b.players.some((q: any) => q.id === +p.id)).map((p: any) => p.name) : []
  const gone = b.absent.filter((x: any) => x.side === tab), one = ['GO', 'AS', 'GA', 'TA'].includes(st)
  const Opt = ({ x, t }: any) => <button type="button" aria-pressed={has(x)} aria-label={`${x.label}, ${pct(x.prob)}, cuota ${price(x)}`} onClick={() => tap(x)} className={`num rounded-lg min-h-11 min-w-[3.4rem] px-2 leading-tight text-center ${has(x) ? 'bg-pitch text-black' : 'bg-raise hover:bg-line'}`}>{t && <span className={`block text-[12px] ${has(x) ? '' : 'text-mute'}`}>{t}</span>}<span className="block font-semibold">{pct(x.prob)}</span><span className={`block text-[12px] ${has(x) ? '' : 'text-mute'}`}>{price(x)}</span></button>
  return <section><h2 className="text-xl">Hazla a tu gusto</h2><p className="text-mute text-sm mt-1 mb-3">Cada botón muestra la probabilidad y, debajo, la cuota. Tócalo para añadirlo al boleto, que calcula las dos para todas juntas.</p>
    <div className="mb-3"><Seg label="Equipo" value={tab} onChange={setTab} items={[['home', m.home.name], ['away', m.away.name], ['team', 'Partido']]} /></div>
    {tab === 'team' ? <Panel className="!p-2"><ul>{d.rows.map((x: any) => <li key={x.market + x.sel} className="flex items-center justify-between gap-3 px-2 py-1.5 border-t border-line first:border-0"><span>{x.label}</span><Opt x={x} /></li>)}</ul></Panel> : <>
      <div className="scroll-x no-bar flex gap-2 pb-3">{STATS.map(([k, n]) => <Chip key={k} on={st === k} onClick={() => setSt(k)}>{n}</Chip>)}</div>
      <Panel className="!p-2"><ul>{ps.map(({ p, xs }: any) => <li key={p.id} className="flex items-center justify-between gap-2 px-2 py-2 border-t border-line first:border-0"><div className="min-w-0"><div className="font-medium leading-tight">{p.name}</div><div className="text-[13px] text-mute leading-tight mt-0.5">{off[tab] ? 'Titular confirmado' : `Titular ${p.starts} de ${p.of}`}, <span className="num">{num(p90(p, st))}</span> por 90 min</div></div>
        <div className="flex gap-1 shrink-0">{xs.map((x: any) => <Opt key={x.market} x={x} t={one ? null : `${+x.market.slice(-3) + .5}+`} />)}</div></li>)}</ul></Panel>
      {none.length > 0 && <p className="text-sm text-mute mt-3">Titulares sin datos recientes suficientes con este equipo: {none.join(', ')}.</p>}
      {gone.length > 0 && !off[tab] && <Note className="mt-3">Habituales que no entraron en la última convocatoria: {gone.map((x: any) => x.name).join(', ')}. La fuente no dice el motivo.</Note>}</>}
  </section>
}
