import { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { api, dayRange, num, pct, qs, stamp, time, useApi } from '../lib'
import { Btn, Chip, Conf, DayPick, Empty, Ev, Field, Head, Icon, Input, Load, Loading, Note, Panel, Seg, Select, When } from '../ui'
import { Correl, Totals, toLegs, useSlip } from '../slip'
import { useMe } from '../App'

const INFO: any = { conservadora: 'Dos o tres selecciones con probabilidad individual alta.', equilibrada: 'De tres a seis selecciones, con cuota total entre 4 y 9.', alta: 'De cuatro a nueve selecciones, con cuota total entre 15 y 45.', muyalta: 'De seis a doce selecciones, con cuota total entre 50 y 300.', personalizada: 'Elige partidos, mercados, cuota objetivo y número de selecciones.' }
export default function Combos() {
  const { me, cat } = useMe(); const st = (useLocation().state as any) || {}
  const [d, setD] = useState(st.d || 0); const [ids, setIds] = useState<number[]>(st.ids || []); const [mode, setMode] = useState(st.ids ? 'personalizada' : 'conservadora')
  const [target, setTarget] = useState('5'); const [legs, setLegs] = useState(me.settings.legs); const [mk, setMk] = useState<string[]>(['1X2', 'OU2.5', 'BTTS', 'DC']); const [res, set] = useState<any>(null); const [err, setErr] = useState(''); const [busy, setBusy] = useState(false); const [pick, setPick] = useState(false)
  const r = dayRange(d); const q = useApi('/matches' + qs({ start: r.start, end: r.end })); const list = (q.data?.items || []).filter((m: any) => m.p && m.status === 'scheduled')
  const custom = mode === 'personalizada'
  const run = async () => { setBusy(true); setErr(''); try { set(await api('/combos', 'POST', { start: r.start, end: r.end, ids, mode, markets: custom ? mk : [], target: Math.min(Math.max(parseFloat(target.replace(',', '.')) || 5, 1.2), 1000), max_legs: legs })) } catch (e: any) { setErr(e.message); set(null) } setBusy(false) }
  useEffect(() => { if (custom && !st.ids) { set(null); return } run() }, [mode, d, custom ? '' : ids.join()])
  const tg = (i: number) => setIds(s => s.includes(i) ? s.filter(x => x !== i) : [...s, i])
  return <><Head title="Combinadas" aside={<DayPick value={d} to={6} onChange={(v: number) => { setD(v); setIds([]) }} />}>Cada propuesta muestra la probabilidad real estimada de acertarla entera.</Head>
    <div className="mb-3"><Seg label="Modalidad" value={mode} onChange={setMode} items={[['conservadora', 'Conservadora'], ['equilibrada', 'Equilibrada'], ['alta', 'Cuota alta'], ['muyalta', 'Cuota muy alta'], ['personalizada', 'Personalizada']]} /></div>
    <p className="text-soft mb-4">{INFO[mode]}</p>
    {(mode === 'alta' || mode === 'muyalta') && <Note kind="warn" className="mb-4">Multiplicar cuotas multiplica también el riesgo: estas combinadas fallan más de {mode === 'alta' ? '9 de cada 10' : '98 de cada 100'} veces.</Note>}
    <Panel className="mb-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3"><span>{ids.length ? `${ids.length} partidos elegidos` : `Todos los partidos analizables del día (${list.length})`}</span><div className="flex gap-2">{ids.length > 0 && <Btn kind="ghost" onClick={() => setIds([])}>Usar todos</Btn>}<Btn aria-expanded={pick} onClick={() => setPick(!pick)}>{pick ? 'Ocultar partidos' : 'Elegir partidos'}</Btn></div></div>
      {pick && <div className="max-h-80 overflow-y-auto bg-black rounded-lg p-1 grid md:grid-cols-2">{list.map((m: any) => <label key={m.id} className="flex items-center gap-3 px-2 min-h-11 rounded hover:bg-raise cursor-pointer"><input type="checkbox" className="w-5 h-5 accent-[#2f9e62]" checked={ids.includes(m.id)} onChange={() => tg(m.id)} /><span className="num text-sm text-mute">{time(m.kickoff)}</span><span className="truncate"><span className="mr-1.5" aria-hidden>{m.comp.flag}</span>{m.home.name} - {m.away.name}</span></label>)}</div>}
      {custom && <><div className="grid sm:grid-cols-2 gap-4"><Field label="Cuota total objetivo"><Input inputMode="decimal" value={target} onChange={(e: any) => setTarget(e.target.value)} /></Field><Field label="Número de selecciones"><Select className="w-full" value={legs} onChange={(e: any) => setLegs(+e.target.value)}>{[2, 3, 4, 5, 6, 8, 10, 12].map(n => <option key={n}>{n}</option>)}</Select></Field></div>
        <div><div className="text-sm text-soft mb-2">Mercados permitidos</div><div className="flex flex-wrap gap-2">{cat.markets.map((m: any) => <Chip key={m.code} on={mk.includes(m.code)} onClick={() => setMk(s => s.includes(m.code) ? s.filter(x => x !== m.code) : [...s, m.code])}>{m.name}</Chip>)}</div><p className="text-[13px] text-mute mt-2">Solo se usan selecciones con cuota real. Si una casa no ha publicado la de un mercado, introdúcela en el comparador.</p></div>
        <Btn kind="main" disabled={!mk.length || busy || ids.length === 1} onClick={run}>Generar combinadas</Btn></>}
    </Panel>
    {err && <Note kind="warn">{err}</Note>}{busy && !res ? <Loading text="Buscando combinaciones" /> : res && (!res.items.length ? <Empty title="Sin propuestas">{res.why_none}</Empty> : <div className={`space-y-5 ${busy ? 'opacity-50' : ''}`}>{res.note && <Note kind="warn">{res.note}</Note>}{res.items.map((c: any, i: number) => <Combo key={i} c={c} n={i + 1} name={res.name} />)}</div>)}
  </>
}

function Combo({ c, n, name }: any) {
  const slip = useSlip()
  return <Panel><div className="flex items-center justify-between gap-3 mb-3"><h2>{name}, propuesta {n}<span className="block text-sm font-normal text-mute">{c.legs.length} selecciones</span></h2><Btn onClick={() => { slip.set(toLegs(c.legs)); slip.setOpen(true) }}>Pasar al boleto</Btn></div><Totals r={c} />
    <ul className="divide-y divide-line mt-2">{c.legs.map((x: any) => <li key={x.match.id + x.market}><details className="group"><summary className="py-3 flex items-center gap-3"><div className="min-w-0 flex-1"><div className="font-medium">{x.label}</div><div className="text-sm text-mute"><span className="mr-1.5" aria-hidden>{x.match.comp.flag}</span>{x.match.home.name} - {x.match.away.name} <span className="ml-1"><When m={x.match} day /></span></div></div><div className="text-right num"><div className="font-semibold">{num(x.odds)}</div><div className="text-sm text-mute">{pct(x.prob)}</div></div><Icon n="down" s={17} className="text-mute group-open:rotate-180 transition-transform" /></summary>
      <div className="pb-4 text-sm text-soft space-y-3"><div className="flex flex-wrap gap-x-5 gap-y-1"><Conf c={x.confidence} /><span>{x.book}, <span className={x.odds_stale ? 'text-warn' : ''}>{stamp(x.odds_at)}</span></span><span className="num">Compensa desde {num(x.fair)}</span><span>Valor <Ev v={x.ev} /></span></div><ul className="space-y-1">{x.reasons.map((t: string) => <li key={t}>{t}</li>)}</ul><div><b className="text-ink font-semibold">Riesgos.</b> {x.risks.join(' ')}</div></div></details></li>)}</ul>
    <div className="space-y-2 mt-2"><Correl r={c} />{!c.correlations.length && <p className="text-[13px] text-mute">Son partidos distintos, sin correlación directa. El intervalo refleja el posible error del modelo. Comprueba que las cuotas siguen vigentes{new Set(c.legs.map((l: any) => l.book)).size > 1 ? ' y ten en cuenta que proceden de operadores distintos: en una sola casa la cuota total será algo menor' : ''}.</p>}</div></Panel>
}
