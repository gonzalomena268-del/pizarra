import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { cap, dateShort, num, pct, stamp, useApi } from '../lib'
import { AddBtn, Bar3, Btn, Comp, Conf, Crest, Empty, Ev, Figures, Icon, Load, Note, Panel, price, Seg, When, Why } from '../ui'
import { Duel, Legend, Lines } from '../charts'

export default function Match() {
  const { id } = useParams(); const q = useApi('/match/' + id, 60000); const [tab, setTab] = useState('p')
  return <Load q={q} text="Analizando el partido">{(a: any) => <>
    <Top a={a} />
    {a.warning && <Note kind="warn" className="mb-4">API-Football no ha respondido bien: {a.warning}</Note>}
    {a.prediction && <Link to={'/crear/' + a.match.id} className="mb-5 flex items-center gap-3 rounded-xl bg-turf text-grass px-4 py-2.5 min-h-14 hover:text-ink"><Icon n="slip" /><span className="flex-1"><b className="font-semibold">Crear apuesta</b><span className="block text-sm text-soft">Faltas, tiros, goles y tarjetas de los jugadores de este partido</span></span><Icon n="right" s={18} /></Link>}
    <div className="mb-5"><Seg label="Secciones del análisis" value={tab} onChange={setTab} items={[['p', 'Pronóstico'], ['e', 'Estadísticas'], ['h', 'Enfrentamientos'], ['a', 'Alineaciones y bajas']]} /></div>
    {tab === 'p' && <Forecast a={a} />}{tab === 'e' && <Teams a={a} />}{tab === 'h' && <H2H a={a} />}{tab === 'a' && <Lineups a={a} />}
    <p className="text-[13px] text-mute mt-6">Datos confirmados: {a.stats_source.name}{a.stats_source.at && `, publicados el ${stamp(a.stats_source.at)}`}.{a.standings_at && ` Clasificación: ESPN, ${stamp(a.standings_at)}.`} {a.prediction && `Estimaciones: modelo ${a.prediction.model_version}, calculadas el ${stamp(a.prediction.fitted_at)}.`}</p>
  </>}</Load>
}

const Form = ({ f }: any) => <span className="inline-flex gap-1" aria-label={'Últimos resultados: ' + f.map((x: any) => x.res).join(' ')}>{f.map((x: any, i: number) => <span key={i} title={`${dateShort(x.ko)}: ${x.gf}-${x.ga} contra ${x.opp.name} (${x.home ? 'casa' : 'fuera'})`} className={`w-5 h-5 rounded text-[12px] font-semibold grid place-items-center ${x.res === 'V' ? 'bg-pitch text-white' : x.res === 'E' ? 'bg-draw text-ink' : 'bg-line text-soft'}`}>{x.res}</span>)}</span>

function Top({ a }: any) {
  const m = a.match, T = ({ t, p }: any) => <Link to={'/equipo/' + t.id} className="flex flex-col items-center text-center gap-2 min-w-0 hover:text-grass"><Crest t={t} s={60} /><span className="wide font-semibold text-[17px] md:text-xl leading-tight text-balance">{t.name}</span><span className="hidden sm:block"><Form f={p.form.slice(-5)} /></span></Link>
  const k = a.prediction?.components['Estimación final']
  return <header className="mb-5">
    <div className="text-sm text-mute flex flex-wrap gap-x-4 gap-y-1 justify-center mb-4"><Comp c={m.comp} /><span>{cap(new Date(m.kickoff).toLocaleDateString('es-ES', { weekday: 'long', day: 'numeric', month: 'long' }))}</span>{m.venue && <span>{m.venue}</span>}{m.referee && <span>Árbitro: {m.referee}</span>}</div>
    <h1 className="sr-only">{m.home.name} - {m.away.name}</h1>
    <div className="grid grid-cols-[1fr_auto_1fr] items-center gap-3 max-w-2xl mx-auto"><T t={m.home} p={a.home} /><div className="text-center px-1">{m.status === 'live' || m.status === 'finished' ? <div className="num wide text-4xl font-bold">{m.hg ?? '-'}–{m.ag ?? '-'}</div> : <div className="num wide text-3xl font-bold">{new Date(m.kickoff).toLocaleTimeString('es-ES', { hour: '2-digit', minute: '2-digit' })}</div>}{m.status !== 'scheduled' && <When m={m} />}</div><T t={m.away} p={a.away} /></div>
    {k && <div className="max-w-2xl mx-auto mt-5"><Bar3 p={k} h={14} labels={false} /><div className="flex justify-between text-sm mt-1.5 num"><span><b className="font-semibold text-base">{pct(k[0], 1)}</b> <span className="text-mute">local</span></span><span><b className="font-semibold text-base">{pct(k[1], 1)}</b> <span className="text-mute">empate</span></span><span><b className="font-semibold text-base">{pct(k[2], 1)}</b> <span className="text-mute">visitante</span></span></div></div>}
  </header>
}

function Forecast({ a }: any) {
  const p = a.prediction, m = a.match; const g0 = p ? Object.keys(p.groups) : []; const [g, setG] = useState('Resultado'); const [open, setOpen] = useState<string | null>(null)
  if (!p) return <Empty title="Sin pronóstico">{a.why_none}</Empty>
  const rows = p.markets.filter((x: any) => p.groups[g].includes(x.market)), names = [...new Set(rows.map((x: any) => x.market))] as string[]
  return <div className="grid grid-cols-1 xl:grid-cols-[1fr_23rem] gap-5 items-start">
    <div className="min-w-0 space-y-5">
      <Panel className="!p-0"><div className="p-4 pb-2"><Seg label="Grupo de mercados" value={g} onChange={setG} items={g0.map(x => [x, x])} /></div>
        {names.map(k => <div key={k} className="px-2 pb-2"><h3 className="px-2 pt-3 pb-1 flex justify-between items-center gap-2">{rows.find((x: any) => x.market === k).market_name}<Conf c={rows.find((x: any) => x.market === k).confidence} /></h3>
          <div className="num hidden sm:grid grid-cols-[1fr_3.4rem_3.2rem_3.4rem_4rem_2.75rem] gap-x-1 text-[12px] text-mute px-2"><span>Selección</span><span className="text-right">Prob.</span><span className="text-right">Cuota</span><span className="text-right" title="Cuota mínima para que compense">Mínima</span><span className="text-right">Valor</span><span /></div>
          {rows.filter((x: any) => x.market === k).map((x: any) => { const key = x.market + x.sel, on = open === key; return <div key={key} className={on ? 'bg-well rounded-lg my-1' : ''}>
            <div className="num grid grid-cols-[1fr_auto_2.75rem] sm:grid-cols-[1fr_3.4rem_3.2rem_3.4rem_4rem_2.75rem] gap-x-2 sm:gap-x-1 items-center px-2 min-h-12"><button aria-expanded={on} onClick={() => setOpen(on ? null : key)} className="text-left leading-snug min-h-12 py-1.5 flex items-center gap-1.5 min-w-0"><Icon n="down" s={15} className={'text-mute transition-transform ' + (on ? 'rotate-180' : '')} /><span>{x.label}<span className="block sm:hidden text-[13px] text-mute">cuota <span className="text-ink">{price(x)}</span>, compensa desde {num(x.fair)}{x.odds && <>, valor <Ev v={x.ev} /></>}</span></span></button>
              <span className="text-right font-semibold">{pct(x.prob)}</span><span className={`text-right hidden sm:block ${x.odds ? '' : 'text-mute'}`}>{price(x)}</span><span className="text-right text-soft hidden sm:block">{num(x.fair)}</span><span className="text-right text-sm hidden sm:block">{x.ev != null ? <Ev v={x.ev} /> : <span className="text-mute">—</span>}</span><span className="text-right"><AddBtn x={x} m={m} small /></span></div>
            {on && <><div className="px-4 pb-3"><Figures x={x} /></div><Why x={x} open /></>}
          </div> })}</div>)}
        <p className="px-4 pb-4 text-[13px] text-mute">La cuota mínima («compensa desde») es la que haría falta según Pizarra, no la que paga una casa. Con «≈», nadie ha publicado la cuota y se muestra la habitual. En gris, la de una casa de fuera de España. <Link to={'/cuotas/' + m.id} className="underline">Introducir cuotas o compararlas</Link></p></Panel>
      <Panel><h2>Qué dice cada modelo</h2><p className="text-mute text-sm mt-1 mb-4">Si discrepan mucho, la incertidumbre es mayor. La estimación final pondera todos según su acierto pasado.</p>
        <Legend items={[{ name: m.home.name, color: 'var(--color-pitch)' }, { name: 'Empate', color: 'var(--color-draw)' }, { name: m.away.name, color: 'var(--color-away)' }]} />
        <div className="space-y-3 mt-3">{Object.entries(p.components).map(([k, v]: any) => <div key={k} className="grid sm:grid-cols-[12rem_1fr_6rem] gap-x-3 gap-y-1 items-center"><span className={k === 'Estimación final' ? 'font-semibold' : 'text-soft'}>{k}</span>{v ? <Bar3 p={v} h={8} /> : <span className="text-mute text-sm">Sin cuotas publicadas</span>}<span className="num text-sm text-mute sm:text-right">{p.components_ou[k] != null && <>{pct(p.components_ou[k])} +2,5</>}</span></div>)}</div></Panel>
    </div>
    <div className="space-y-5">
      <Panel><h2>Marcadores más probables</h2><p className="text-sm text-mute mt-1 mb-3">Goles esperados: {num(p.lh)} de {m.home.name} y {num(p.la)} de {m.away.name}.</p><Grid p={p} m={m} />
        <ol className="mt-4 grid grid-cols-3 gap-2 num">{p.top_scores.map((s: any) => <li key={`${s.h}${s.a}`} className="bg-well rounded-lg py-1.5 text-center"><b className="font-semibold">{s.h}–{s.a}</b> <span className="text-sm text-mute">{pct(s.p, 1)}</span></li>)}</ol>
        <p className="text-[13px] text-mute mt-3">Incluso el marcador más probable falla {pct(1 - p.top_scores[0].p)} de las veces.</p></Panel>
      <Panel><h2 className="mb-2">Contexto</h2><ul className="space-y-2 text-sm text-soft">
        {(a.context || []).map((x: string) => <li key={x}>{x}.</li>)}
        <li>Descanso: {m.home.name}, {p.rest[0]}{p.rest[0] >= 21 ? ' o más' : ''} días; {m.away.name}, {p.rest[1]}{p.rest[1] >= 21 ? ' o más' : ''}.</li><li>Partidos en los últimos 14 días: {p.load14[0]} y {p.load14[1]}.</li><li>Índice Elo: {num(p.elo[0], 0)} y {num(p.elo[1], 0)}.</li>
        <li>Datos usados: {p.n[0]} y {p.n[1]} partidos del último año.</li></ul></Panel>
    </div>
  </div>
}

/** Matriz de marcadores como pizarra táctica: cada casilla es un resultado. */
function Grid({ p, m }: any) {
  const [h, set] = useState<any>(null); const mx = Math.max(...p.matrix.flat())
  return <div><div className="flex gap-2"><div className="flex items-center"><span className="text-[12px] text-mute [writing-mode:vertical-rl] rotate-180 truncate max-h-44">{m.home.name}</span></div><div className="flex-1">
    <div className="grid grid-cols-[1.25rem_repeat(6,1fr)] gap-0.5 num" onPointerLeave={() => set(null)}>{p.matrix.map((r: any, i: number) => [<span key={'r' + i} className="text-[12px] text-mute grid place-items-center">{i}</span>, ...r.map((v: number, j: number) => <div key={i + '-' + j} onPointerEnter={() => set([i, j, v])} onPointerDown={() => set([i, j, v])} className="aspect-square rounded-sm grid place-items-center text-[12px]" style={{ background: `color-mix(in oklab, var(--color-pitch) ${Math.round((v / mx) * 62)}%, var(--color-well))`, color: 'var(--color-ink)' }}>{v >= 0.03 ? Math.round(v * 100) : ''}</div>)])}
      <span />{[0, 1, 2, 3, 4, 5].map(j => <span key={j} className="text-[12px] text-mute text-center">{j}</span>)}</div>
    <div className="flex justify-between text-[12px] text-mute mt-1 pl-6"><span className="truncate">{m.away.name}</span><span className="num text-soft" aria-live="polite">{h ? `${h[0]}–${h[1]}: ${pct(h[2], 1)}` : 'en %'}</span></div></div></div></div>
}

const M: any[] = [['Puntos por partido', (t: any) => t.overall.ppg], ['Goles marcados', (t: any) => t.overall.gf_avg], ['Goles recibidos', (t: any) => t.overall.ga_avg], ['xG a favor', 'xg'], ['xG en contra', 'xga'], ['Tiros', 'shots'], ['Tiros a puerta', 'sot'], ['Posesión', 'poss', (v: any) => num(v, 0) + '\u00a0%'], ['Córneres', 'corners'], ['Córneres totales del partido', 'corners_t'], ['Tarjetas', 'cards'],
  ['Ambos marcan', 'btts', pct], ['Más de 1,5 goles', 'o15', pct], ['Más de 2,5 goles', 'o25', pct], ['Más de 3,5 goles', 'o35', pct], ['Portería a cero', 'cs', pct], ['Marca primero', 'first', pct], ['Goles en la primera parte', 'h1'], ['Goles en la segunda parte', 'h2']]
export const duels = (H: any, A: any, sc = 'avg') => M.map(([l, k, f]: any) => { const g = (t: any) => typeof k === 'function' ? k(t) : t[sc][k]?.v; const n = typeof k === 'string' ? `Basado en ${H[sc][k]?.n ?? 0} y ${A[sc][k]?.n ?? 0} partidos` : ''; return (typeof k === 'string' && !H[sc][k] && !A[sc][k]) ? null : <Duel key={l} label={l} a={g(H)} b={g(A)} fmt={f || num} note={n} /> })

const recRow = (t: any, n: string, r: any) => <tr key={n} className="border-t border-line"><th scope="row" className="text-left font-normal text-soft py-2 pr-2">{n}</th><td className="text-right">{r.n}</td><td className="text-right">{r.w}</td><td className="text-right">{r.d}</td><td className="text-right">{r.l}</td><td className="text-right">{r.gf}-{r.ga}</td><td className="text-right font-medium">{r.n ? pct(r.win) : '—'}</td></tr>
export const Record = ({ t }: any) => <div className="scroll-x"><table className="w-full text-sm"><thead><tr className="text-mute text-right"><th className="text-left font-medium pb-1">Balance</th>{['PJ', 'V', 'E', 'D', 'Goles', 'Gana'].map(x => <th key={x} className="font-medium pl-2 pb-1">{x}</th>)}</tr></thead><tbody>{recRow(t, 'Liga, temporada', t.overall)}{recRow(t, 'En casa', t.home)}{recRow(t, 'Fuera', t.away)}{recRow(t, 'Últimos 5', t.last5)}{recRow(t, 'Últimos 10', t.last10)}</tbody></table></div>
export const Trend = ({ ts }: any) => { const s = ts.filter((t: any) => t.trend?.length > 1).map((t: any, i: number) => ({ name: t.team.name, color: i || t._alt ? 'var(--color-away)' : 'var(--color-pitch)', pts: t.trend.map((p: any) => ({ x: +new Date(p.ko), y: p.v, label: dateShort(p.ko) })) })); return s.length ? <Lines series={s} min={0} max={3} /> : <p className="text-mute text-sm">Hacen falta al menos 6 partidos de liga esta temporada.</p> }

function Teams({ a }: any) {
  const [sc, setSc] = useState('avg'); const H = a.home, A = a.away
  return <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 items-start">
    <Panel><h2 className="mb-3">Comparación por partido</h2><div className="flex gap-2 mb-3"><Btn className={sc === 'avg' ? '!bg-pitch !text-white' : ''} onClick={() => setSc('avg')}>Toda la liga</Btn><Btn className={sc === 'v' ? '!bg-pitch !text-white' : ''} onClick={() => setSc('v')}>Casa y fuera</Btn></div>
      <Legend items={[{ name: H.team.name + (sc === 'v' ? ' en casa' : ''), color: 'var(--color-pitch)' }, { name: A.team.name + (sc === 'v' ? ' fuera' : ''), color: 'var(--color-away)' }]} />
      {sc === 'avg' ? duels(H, A) : duels({ ...H, v: H.avg_home, overall: H.home }, { ...A, v: A.avg_away, overall: A.away }, 'v')}<p className="text-[13px] text-mute mt-2">Datos de liga de esta temporada. «Sin dato» significa que la fuente no lo publica.</p></Panel>
    <div className="space-y-5">
      {[H, A].map((t: any) => <Panel key={t.team.id}><div className="flex items-center gap-2.5 mb-3"><Crest t={t.team} s={26} /><h2>{t.team.name}</h2>{t.table && <span className="ml-auto text-sm text-soft num">{t.table.pos}.º, {t.table.pts} puntos</span>}</div><Record t={t} />
        <div className="mt-4 flex flex-wrap items-center gap-3"><Form f={t.form} />{t.streak && <span className="text-sm text-soft">{t.streak.n > 1 ? `${t.streak.n} ${({ V: 'victorias', E: 'empates', D: 'derrotas' } as any)[t.streak.res]} seguidas`.replace('empates seguidas', 'empates seguidos') : ''}</span>}</div>
        <p className="text-sm text-mute mt-2">Elo medio de los últimos 5 rivales: <span className="num text-soft">{num(t.opp_elo5, 0)}</span> (el suyo es {num(t.elo, 0)}).</p></Panel>)}
      <Panel><h2>Evolución</h2><p className="text-sm text-mute mb-3">Puntos por partido, media de 5 jornadas.</p><Trend ts={[H, A]} /></Panel>
    </div>
  </div>
}

function H2H({ a }: any) {
  const h = a.h2h, H = a.match.home.name
  if (!h.n) return <Empty title="Sin enfrentamientos registrados">La base de datos empieza en {h.since} y no recoge ninguno entre estos equipos.</Empty>
  return <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 items-start"><Panel><h2 className="mb-3">Balance desde {h.since}</h2><Bar3 p={[h.w / h.n, h.d / h.n, h.l / h.n]} labels={false} h={12} /><div className="flex justify-between text-sm mt-2 num"><span>{h.w} de {H}</span><span>{h.d} empates</span><span>{h.l} de {a.match.away.name}</span></div>
    <dl className="grid grid-cols-2 gap-4 mt-5 num">{[['Goles por partido', num(h.goals)], ['Ambos marcan', pct(h.btts)], ['Córneres por partido', h.corners == null ? 'Muestra insuficiente' : num(h.corners, 1)], ['Tarjetas por partido', h.cards == null ? 'Muestra insuficiente' : num(h.cards, 1)]].map(([k, v]) => <div key={k}><dt className="text-sm text-mute">{k}</dt><dd className={v.length > 10 ? 'text-soft text-sm' : 'text-lg font-semibold'}>{v}</dd></div>)}</dl>
    {h.n < 6 && <Note className="mt-4">Son solo {h.n} partidos: sirven de contexto, no de tendencia. El modelo no los usa como factor aparte.</Note>}</Panel>
    <Panel className="!p-2"><h2 className="px-3 pt-2 pb-1">Últimos partidos</h2>{h.matches.map((m: any) => <Link key={m.id} to={'/partido/' + m.id} className="grid grid-cols-[5rem_1fr_auto] gap-3 px-3 py-2.5 rounded-lg hover:bg-raise"><span className="text-sm text-mute num">{dateShort(m.ko)}</span><span className="truncate">{m.home.name} - {m.away.name}</span><b className="num font-semibold">{m.hg}–{m.ag}</b></Link>)}</Panel></div>
}

function Lineups({ a }: any) {
  const L = a.lineups, I = a.injuries, has = L && Object.values(L).some((t: any) => t.players.some((p: any) => p.starter))
  const ST: any = { possessionPct: 'Posesión (%)', totalShots: 'Tiros', shotsOnTarget: 'Tiros a puerta', wonCorners: 'Córneres', foulsCommitted: 'Faltas', yellowCards: 'Amarillas', redCards: 'Rojas', saves: 'Paradas' }
  return <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 items-start">
    {a.live_stats?.home && <Panel className="lg:col-span-2"><h2 className="mb-2">Estadísticas del partido</h2><Legend items={[{ name: a.match.home.name, color: 'var(--color-pitch)' }, { name: a.match.away.name, color: 'var(--color-away)' }]} />{Object.entries(ST).map(([k, l]: any) => a.live_stats.home[k] != null && <Duel key={k} label={l} a={parseFloat(a.live_stats.home[k])} b={parseFloat(a.live_stats.away?.[k])} fmt={(v: any) => num(v, 0)} />)}</Panel>}
    <Panel><h2 className="mb-3">Alineaciones</h2>{has ? <div className="grid grid-cols-2 gap-4">{['home', 'away'].map(s => L[s] && <div key={s}><h3>{a.match[s].name}</h3><p className="text-sm text-mute mb-2">{L[s].formation || 'Sistema sin confirmar'}</p><ul className="text-sm space-y-1">{L[s].players.filter((p: any) => p.starter).map((p: any) => <li key={p.name} className="flex gap-2"><span className="num text-mute w-5 text-right">{p.num}</span>{p.name}</li>)}</ul></div>)}</div> : <p className="text-mute">Todavía no son oficiales. Suelen publicarse una hora antes del inicio. Pizarra no muestra alineaciones probables porque no tiene una fuente fiable.</p>}{has && <p className="text-[13px] text-mute mt-4">Dato confirmado. Fuente: ESPN, {stamp(a.lineups_at)}.</p>}</Panel>
    <Panel><h2 className="mb-3">Lesiones y sanciones</h2>{I ? <><div className="grid grid-cols-2 gap-4">{['home', 'away'].map(s => <div key={s}><h3 className="mb-2">{a.match[s].name}</h3><ul className="text-sm space-y-1.5">{I.items.filter((p: any) => p.team === s).map((p: any) => <li key={p.player}>{p.player}<span className="block text-mute">{p.reason || p.type}</span></li>)}{!I.items.some((p: any) => p.team === s) && <li className="text-mute">Ninguna comunicada</li>}</ul></div>)}</div><p className="text-[13px] text-mute mt-4">Fuente: {I.source}, {stamp(I.at)}. No se suman al cálculo automático: tenlas en cuenta aparte.</p></> : <p className="text-mute">Sin información disponible. Las fuentes gratuitas no dan el motivo de las bajas. El pronóstico no las tiene en cuenta.</p>}{a.absent?.length > 0 && <div className="mt-4"><h3>Habituales fuera de la última convocatoria</h3><ul className="text-sm mt-2 space-y-1">{a.absent.map((p: any) => <li key={p.id}>{p.name} <span className="text-mute">({a.match[p.side].name}, titular {p.starts} de {p.of})</span></li>)}</ul><p className="text-[13px] text-mute mt-2">Puede ser por lesión, sanción, descanso o decisión técnica: la fuente no lo indica.</p></div>}</Panel>
  </div>
}
