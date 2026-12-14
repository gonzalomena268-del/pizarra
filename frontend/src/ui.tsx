import { ReactNode, useState } from 'react'
import { Link } from 'react-router-dom'
import { cap, dayName, dayRange, num, pct, sgn, stamp, time } from './lib'
import { useSlip } from './slip'

const P: any = {
  home: 'M3 11 12 3l9 8M5 9.5V21h14V9.5M10 21v-6h4v6', cal: 'M4 6h16v15H4zM4 10h16M8 3v4M16 3v4', lens: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM16.2 16.2 21 21', one: 'M4 7h16v4a2 2 0 0 0 0 4v3H4v-3a2 2 0 0 0 0-4zM14 7v11',
  link: 'M6 5h8v5H6zM10 14h8v5h-8zM10 10v4M14 10v4', star: 'm12 3 2.7 5.8 6.3.8-4.6 4.4 1.2 6.2L12 17.1 6.4 20.2l1.2-6.2L3 9.6l6.3-.8z', scale: 'M12 4v16M7 20h10M5 7h14M5 7l-3 7h6zM19 7l-3 7h6z', bars: 'M5 20V11M12 20V4M19 20v-6',
  clock: 'M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 8v4l3 2', gear: 'M4 7h9M17 7h3M4 17h3M11 17h9M15 4.8a2.2 2.2 0 1 0 0 4.4 2.2 2.2 0 0 0 0-4.4zM9 14.8a2.2 2.2 0 1 0 0 4.4 2.2 2.2 0 0 0 0-4.4z', bell: 'M6 17V11a6 6 0 0 1 12 0v6l2 1H4zM10 21h4', more: 'M4 7h16M4 12h16M4 17h16',
  slip: 'M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h3M15.5 11v4M13.5 13h4',
  x: 'M6 6l12 12M18 6 6 18', plus: 'M12 5v14M5 12h14', check: 'm5 12.5 4.5 4.5L19 7.5', down: 'm6 9 6 6 6-6', left: 'm14 6-6 6 6 6', right: 'm10 6 6 6-6 6', warn: 'M12 4 2.5 20h19zM12 10v5M12 17.5v.5', info: 'M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 11v5M12 8v.5', trash: 'M5 7h14M9 7V4h6v3M7 7l1 13h8l1-13',
}
export const Icon = ({ n, s = 20, className = '' }: any) => <svg width={s} height={s} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className={'shrink-0 ' + className} aria-hidden><path d={P[n]} /></svg>

export const Panel = ({ children, className = '', ...p }: any) => <section className={'bg-panel rounded-xl p-4 md:p-5 ' + className} {...p}>{children}</section>
export const Btn = ({ kind = 'plain', className = '', ...p }: any) => {
  const k: any = { main: 'bg-pitch text-white font-semibold hover:bg-grass', plain: 'bg-raise text-ink hover:bg-line', ghost: 'text-soft hover:text-ink hover:bg-raise', bad: 'bg-raise text-miss hover:bg-line' }
  return <button type="button" {...p} className={`inline-flex items-center justify-center gap-2 rounded-lg px-4 min-h-11 text-[15px] transition-colors disabled:opacity-45 ${k[kind]} ${className}`} />
}
export const Seg = ({ value, onChange, items, label }: any) => <div role="tablist" aria-label={label} className="scroll-x no-bar flex gap-1 bg-panel rounded-lg p-1 w-fit max-w-full border border-line">
  {items.map(([k, t]: any) => <button key={k} role="tab" ref={value === k ? (e => { const b = e?.parentElement; if (b && b.scrollWidth > b.clientWidth) b.scrollLeft = e.offsetLeft - b.offsetLeft - 24 }) : undefined} aria-selected={value === k} onClick={() => onChange(k)} className={`px-3.5 min-h-9 rounded-md whitespace-nowrap text-sm ${value === k ? 'bg-pitch text-white font-semibold' : 'text-soft hover:text-ink'}`}>{t}</button>)}
</div>
export const Chip = ({ on, children, ...p }: any) => <button type="button" aria-pressed={!!on} {...p} className={`rounded-full px-3 min-h-9 text-sm whitespace-nowrap border transition-colors ${on ? 'bg-turf border-pitch text-grass font-medium' : 'border-line text-soft hover:text-ink'}`}>{children}</button>
export const Field = ({ label, hint, children }: any) => <label className="block"><span className="block text-sm text-soft mb-1.5">{label}</span>{children}{hint && <span className="block text-[13px] text-mute mt-1">{hint}</span>}</label>
export const Input = ({ className = '', ...p }: any) => <input {...p} className={'w-full min-h-11 rounded-lg bg-panel border border-line px-3 text-ink placeholder:text-mute ' + className} />
export const Select = ({ className = '', children, ...p }: any) => <select {...p} className={'min-h-11 rounded-lg bg-panel border border-line px-3 text-ink ' + className}>{children}</select>
export const Toggle = ({ on, onChange, children }: any) => <button type="button" role="switch" aria-checked={on} onClick={() => onChange(!on)} className="flex items-center justify-between gap-4 w-full min-h-11 text-left"><span>{children}</span><span className={`w-11 h-6 rounded-full p-0.5 shrink-0 transition-colors ${on ? 'bg-pitch' : 'bg-draw'}`}><span className={`block w-5 h-5 rounded-full bg-white transition-transform ${on ? 'translate-x-5' : ''}`} /></span></button>

export const Crest = ({ t, s = 24 }: any) => {
  const [bad, set] = useState(false)
  const ini = (t?.name || '?').replace(/^(FC|CF|AC|AS|SC|Real) /, '').slice(0, 2)
  if (!t?.logo || bad) return <span className="inline-grid place-items-center rounded-full bg-line text-soft shrink-0 font-semibold" style={{ width: s, height: s, fontSize: s * 0.38 }} aria-hidden>{ini}</span>
  const small = t.logo.startsWith('https://a.espncdn.com/i/') ? `https://a.espncdn.com/combiner/i?img=${t.logo.slice('https://a.espncdn.com'.length)}&h=${s * 3}&w=${s * 3}` : t.logo
  return <img src={small} alt="" width={s} height={s} loading="lazy" onError={() => set(true)} className="object-contain shrink-0" style={{ width: s, height: s }} />
}
export const Comp = ({ c, className = '' }: any) => <span className={'inline-flex items-center gap-1.5 ' + className}><span aria-hidden>{c.flag}</span>{c.name}</span>

export const Conf = ({ c }: any) => {
  const l = typeof c === 'string' ? c : c?.level
  const n = l === 'Alta' ? 3 : l === 'Media' ? 2 : 1
  return <span className="inline-flex items-center gap-1.5 text-sm text-soft whitespace-nowrap" title={c?.score ? `Confianza del modelo: ${c.score} de 100` : undefined}>
    <span className="flex items-end gap-0.5" aria-hidden>{[1, 2, 3].map(i => <span key={i} className={`w-1 rounded-sm ${i <= n ? 'bg-grass' : 'bg-line'}`} style={{ height: 4 + i * 3 }} />)}</span>{l === 'Alta' ? 'Confianza alta' : l === 'Media' ? 'Confianza media' : 'Confianza baja'}</span>
}
export const Ev = ({ v, className = '' }: any) => v == null ? <span className="text-mute">Sin cuota</span> : <span className={`num font-medium ${v > 0 ? 'text-grass' : v > -0.03 ? 'text-soft' : 'text-miss'} ${className}`}>{sgn(v)}</span>

/** Barra 1X2: verde local, gris empate, azul visitante. Siempre con sus cifras. */
export const Bar3 = ({ p, h = 8, labels = true }: any) => <div>
  <div className="flex gap-0.5" style={{ height: h }} role="img" aria-label={`Local ${pct(p[0])}, empate ${pct(p[1])}, visitante ${pct(p[2])}`}>
    {['bg-pitch', 'bg-draw', 'bg-away'].map((c, i) => <span key={i} className={`${c} ${i === 0 ? 'rounded-l' : i === 2 ? 'rounded-r' : ''}`} style={{ width: p[i] * 100 + '%' }} />)}
  </div>
  {labels && <div className="flex justify-between num text-[13px] text-soft mt-1"><span>{pct(p[0])}</span><span>{pct(p[1])}</span><span>{pct(p[2])}</span></div>}
</div>

export const Loading = ({ text = 'Cargando' }: any) => <div className="py-16 text-center text-mute" role="status"><span className="pulse">{text}…</span></div>
export const Empty = ({ title, children }: any) => <div className="py-10 px-4 text-center max-w-md mx-auto"><h3 className="mb-1">{title}</h3><div className="text-mute">{children}</div></div>
export const Note = ({ kind = 'info', children, className = '' }: any) => <div className={`flex gap-2.5 text-sm rounded-lg p-3 ${kind === 'warn' ? 'bg-[#fff0cc] text-[#5a3c00]' : 'bg-raise text-soft'} ${className}`}><Icon n={kind === 'warn' ? 'warn' : 'info'} s={18} className="mt-px" /><div className="min-w-0">{children}</div></div>
export function Load({ q, children, text }: any) {
  if (q.data) return <>{q.error && <Note kind="warn" className="mb-4">{q.error.message} Se muestra lo último cargado.</Note>}{children(q.data)}</>
  if (q.error) return <Empty title="No se ha podido cargar"><p className="mb-4">{q.error.message}</p><Btn onClick={q.reload}>Reintentar</Btn></Empty>
  return <Loading text={text} />
}
export const Head = ({ title, children, aside }: any) => <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3 mb-5"><div className="max-w-2xl"><h1>{title}</h1>{children && <p className="text-mute mt-1.5">{children}</p>}</div>{aside}</header>

export const DayPick = ({ value, onChange, from = 0, to = 7 }: any) => <div className="flex items-center gap-1">
  <Btn kind="ghost" className="!px-2" aria-label="Día anterior" disabled={value <= from} onClick={() => onChange(value - 1)}><Icon n="left" /></Btn>
  <div className="min-w-32 text-center font-medium" aria-live="polite">{dayName(value)}<span className="block text-[13px] leading-tight text-mute font-normal">{dayRange(value).date.toLocaleDateString('es-ES', { day: 'numeric', month: 'long' })}</span></div>
  <Btn kind="ghost" className="!px-2" aria-label="Día siguiente" disabled={value >= to} onClick={() => onChange(value + 1)}><Icon n="right" /></Btn>
</div>

export const Fresh = ({ s }: any) => !s ? null : <p className="text-[13px] text-mute mt-6">Resultados y estadísticas: football-data.co.uk y ESPN, actualizados el {stamp(s.data_at)}. Cuotas publicadas el {stamp(s.odds_published)}. Estimaciones calculadas el {stamp(s.fitted_at)}.</p>

export const Score = ({ m }: any) => m.status === 'finished' || m.status === 'live' ? <span className={`num font-semibold ${m.status === 'live' ? 'text-grass' : ''}`}>{m.hg ?? '-'}–{m.ag ?? '-'}</span> : null
export const When = ({ m, day = false }: any) => m.status === 'live' ? <span className="text-grass num text-sm font-medium whitespace-nowrap"><span className="pulse">●</span> {m.minute || 'En juego'}</span>
  : m.status === 'finished' ? <span className="text-mute text-sm">Final</span> : m.status === 'postponed' ? <span className="text-warn text-sm">Aplazado</span> : <span className="num text-sm text-soft whitespace-nowrap">{day ? cap(dayShort2(m.kickoff)) + ' ' : ''}{time(m.kickoff)}</span>
const dayShort2 = (s: string) => new Date(s).toLocaleDateString('es-ES', { weekday: 'short', day: 'numeric' })

export function MatchRow({ m, check, onCheck, showDay }: any) {
  return <div className="flex items-stretch">
    {onCheck && <label className="flex items-center pl-3 pr-1 cursor-pointer"><input type="checkbox" checked={check} disabled={!m.p} onChange={onCheck} aria-label={`Seleccionar ${m.home.name} - ${m.away.name}`} className="w-5 h-5 accent-pitch" /></label>}
    <Link to={'/partido/' + m.id} className="flex-1 min-w-0 grid grid-cols-[minmax(3rem,auto)_1fr_auto] md:grid-cols-[4.5rem_1fr_13rem] items-center gap-3 px-3 py-2.5 hover:bg-raise rounded-lg">
      {showDay && m.status === 'scheduled' ? <span className="num text-sm text-soft leading-tight"><span className="block whitespace-nowrap">{cap(dayShort2(m.kickoff))}</span>{time(m.kickoff)}</span> : <When m={m} />}
      <div className="min-w-0 space-y-1.5">
        {[['home', 'hg'], ['away', 'ag']].map(([k, g]) => <div key={k} className="flex items-center gap-2"><Crest t={m[k]} s={20} /><span className="min-w-0 leading-tight md:truncate">{m[k].name}</span>
          {(m.status === 'live' || m.status === 'finished') && <span className={`num font-semibold ml-auto md:ml-2 ${m.status === 'live' ? 'text-grass' : ''}`}>{m[g] ?? '-'}</span>}</div>)}
      </div>
      <div className={m.p || m.nodata ? 'w-24 md:w-full' : 'hidden md:block'}>{m.p ? <Bar3 p={m.p} h={6} /> : m.nodata ? <span className="text-[13px] text-mute">Datos insuficientes</span> : null}</div>
    </Link>
  </div>
}

export function AddBtn({ x, m, small }: any) {
  const { legs, toggle } = useSlip()
  const on = legs.some((l: any) => l.match_id === m.id && l.market === x.market && l.sel === x.sel)
  return <button type="button" onClick={e => { e.preventDefault(); e.stopPropagation(); toggle({ match_id: m.id, market: x.market, sel: x.sel, label: x.label, home: m.home.name, away: m.away.name, kickoff: m.kickoff }) }} aria-pressed={on} aria-label={(on ? 'Quitar de' : 'Añadir a') + ' mi boleto: ' + x.label}
    className={`inline-flex items-center justify-center gap-1.5 rounded-lg min-h-10 text-sm shrink-0 ${small ? 'w-10' : 'px-3'} ${on ? 'bg-turf text-grass' : 'bg-raise text-soft hover:text-ink hover:bg-line'}`}><Icon n={on ? 'check' : 'plus'} s={17} />{!small && (on ? 'En mi boleto' : 'Añadir al boleto')}</button>
}

/** Ficha de una selección con toda su justificación. */
export function Pick({ x, rank }: any) {
  const m = x.match
  return <article className="bg-panel rounded-xl">
    <div className="p-4">
      <div className="flex items-start justify-between gap-3">
        <Link to={'/partido/' + m.id} className="min-w-0 group">
          <div className="text-sm text-mute flex flex-wrap gap-x-2 items-center"><Comp c={m.comp} /><When m={m} day /></div>
          <div className="text-soft group-hover:text-ink flex items-center gap-1.5 mt-1 min-w-0"><Crest t={m.home} s={18} /><Crest t={m.away} s={18} /><span className="truncate">{m.home.name} - {m.away.name}</span></div>
        </Link>
        {rank && <div className="text-right shrink-0"><div className="num wide text-xl font-semibold leading-none">{rank}</div></div>}
      </div>
      <div className="flex items-end justify-between gap-3 mt-3">
        <div className="min-w-0"><h3 className="text-lg leading-tight">{x.label}</h3><p className="text-sm text-mute">{x.market_name}</p></div>
        <AddBtn x={x} m={m} small />
      </div>
      <Figures x={x} />
    </div>
    <Why x={x} />
    <More x={x} />
  </article>
}
/** Otras opciones del mismo partido, para no quedarse con una sola. */
function More({ x }: any) {
  const [all, setAll] = useState(false), m = x.match, a = x.more || [], b = x.players || [], n = a.length + b.length - Math.min(a.length, 4) - Math.min(b.length, 3)
  const List = ({ t, xs }: any) => xs.length > 0 && <><h4 className="font-semibold text-sm mt-2 mb-1 first:mt-0">{t}</h4>
    <ul className="divide-y divide-line">{xs.map((y: any) => <li key={y.market + y.sel} className="py-1.5 flex items-center gap-3"><span className="min-w-0 flex-1 leading-snug">{y.label}<span className="block text-[13px] text-mute">{(y.odds ? y.book || y.est_book : y.est_book) || 'cuota aproximada'}</span></span><span className="num text-right leading-tight whitespace-nowrap">{price(y)}<span className="block text-[13px] text-mute">{pct(y.prob)}</span></span><AddBtn x={y} m={m} small /></li>)}</ul></>
  return <div className="border-t border-line px-4 py-3"><List t="Más opciones de este partido" xs={all ? a : a.slice(0, 4)} /><List t="Jugadores, si salen de titulares" xs={all ? b : b.slice(0, 3)} />
    <div className="flex flex-wrap gap-2 mt-2">{n > 0 && <Btn className="!min-h-10 !text-sm" onClick={() => setAll(!all)}>{all ? 'Ver menos' : `Ver ${n} más`}</Btn>}<Link to={'/crear/' + m.id} className="inline-flex items-center gap-1.5 rounded-lg px-3 min-h-10 text-sm bg-raise text-soft hover:text-ink hover:bg-line"><Icon n="slip" s={17} />Crear apuesta</Link></div></div>
}

/** Cuota real de una casa o, si ninguna la ha publicado, la habitual con «≈» delante. */
export const price = (x: any) => x.odds ? num(x.odds) : !x.est_book && x.est > 30 ? '—' : (x.est_book ? '' : '≈ ') + num(x.est)
export const Figures = ({ x }: any) => <dl className="grid grid-cols-4 gap-2 mt-3 num">
  {[['Probabilidad', pct(x.prob, 1), `${Math.round(x.range[0] * 100)} a ${pct(x.range[1])}`], ['Cuota', price(x), x.book ? <>{x.book}{x.odds_stale && <span className="block text-warn">del {stamp(x.odds_at)}</span>}</> : x.est_book || 'aproximada'], ['Compensa desde', num(x.fair), '']].map(([a, b, c]: any) =>
    <div key={a}><dt className="text-[13px] text-mute leading-tight">{a}</dt><dd className="font-semibold text-[17px]">{b}</dd><dd className="text-[12px] text-mute leading-tight">{c}</dd></div>)}
  <div><dt className="text-[13px] text-mute leading-tight" title="Valor esperado por cada euro apostado">Valor<span className="hidden sm:inline"> esperado</span></dt><dd className="text-[17px]"><Ev v={x.ev ?? x.ev_est} className="!font-semibold" /></dd>{x.ev_raw != null && <dd className="text-[12px] text-mute leading-tight">{sgn(x.ev_raw)} sin corregir</dd>}</div>
</dl>
export const Why = ({ x, open = false }: any) => <details className="border-t border-line group" open={open}>
  <summary className="px-4 min-h-11 flex items-center justify-between text-sm text-soft hover:text-ink"><span className="flex items-center gap-3"><Conf c={x.confidence} /></span><span className="flex items-center gap-1">Por qué y riesgos <Icon n="down" s={16} className="group-open:rotate-180 transition-transform" /></span></summary>
  <div className="px-4 pb-4 grid md:grid-cols-2 gap-4 text-sm">
    <div><h4 className="font-semibold mb-1.5">Argumentos</h4><ul className="space-y-1.5 text-soft">{x.reasons.map((r: string) => <li key={r}>{r}</li>)}</ul></div>
    <div><h4 className="font-semibold mb-1.5">Qué puede invalidarlo</h4><ul className="space-y-1.5 text-soft">{x.risks.map((r: string) => <li key={r}>{r}</li>)}</ul>
      {x.implied != null && <p className="text-mute mt-3">La cuota de {num(x.odds)} implica un {pct(x.implied, 1)}{x.implied_fair != null && <>; el mercado sin margen, un {pct(x.implied_fair, 1)}</>}. El modelo sin datos de mercado estima un {pct(x.prob_model, 1)}.{x.odds_at && <> Cuota del {stamp(x.odds_at)}{x.odds_manual ? ', introducida por ti' : ''}.</>}</p>}</div>
  </div>
</details>

export const EvNote = ({ a }: any) => !a ? null : <Note className="mb-5">El valor esperado está corregido con el rendimiento real de {a.n.toLocaleString('es-ES')} cuotas pasadas, porque las estimaciones más optimistas suelen fallar más. En esas pruebas el modelo no superó de forma fiable a las casas. <Link to="/historial?v=fiabilidad" className="underline text-ink">Ver la evaluación completa</Link></Note>
export const Safe = () => <p className="text-[13px] text-mute mt-8 pt-5 border-t border-line max-w-3xl">Las probabilidades son estimaciones con margen de error y ningún pronóstico es seguro. Apuesta solo lo que puedas permitirte perder y no aumentes el importe para recuperar pérdidas. Solo mayores de 18 años. Ayuda gratuita en España: 900 200 225 (FEJAR) y jugarbien.es.</p>
