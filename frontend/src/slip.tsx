import { createContext, useContext, useEffect, useState } from 'react'
import { api, eur, num, pct, sgn } from './lib'
import { Btn, Ev, Field, Icon, Input, Note, price as cuota } from './ui'

const Ctx = createContext<any>(null)
export const useSlip = () => useContext(Ctx)

/*
 * El boleto guarda varias apuestas a la vez: por ejemplo una combinada de varios
 * partidos y una o más simples. Lo que se añade desde un partido va a la apuesta
 * marcada con «Aquí se añade»; las propuestas que se pasan al boleto entran como
 * una apuesta nueva y nunca borran lo que ya había.
 */
const K = 'pizarra-boletos', OLD = 'pizarra-boleto', MAX = 20, BETS = 12
type Bet = { id: string, legs: any[], stake?: string, price?: string }
type State = { bets: Bet[], active: string | null }
const uid = () => Math.random().toString(36).slice(2, 10)
const live = (l: any) => new Date(l.kickoff) > new Date()
const same = (a: any, b: any) => a.match_id === b.match_id && a.market === b.market && a.sel === b.sel
const sameMarket = (l: any) => (x: any) => x.match_id === l.match_id && x.market === l.market
const tidy = (s: State): State => {
  const bets = s.bets.map(b => ({ ...b, legs: b.legs.filter(live) })).filter(b => b.legs.length || b.id === s.active)
  return { bets, active: bets.some(b => b.id === s.active) ? s.active : null }
}
const read = (): State => {
  try {
    const s = JSON.parse(localStorage.getItem(K) || 'null')
    if (s?.bets) return tidy(s)
    const old = JSON.parse(localStorage.getItem(OLD) || '[]')     // boleto de antes: una sola apuesta
    return tidy(old.length ? { bets: [{ id: uid(), legs: old }], active: null } : { bets: [], active: null })
  } catch { return { bets: [], active: null } }
}

export function SlipProvider({ children }: any) {
  const [s, setS] = useState<State>(read); const [open, setOpen] = useState(false)
  useEffect(() => { try { localStorage.setItem(K, JSON.stringify(s)); localStorage.removeItem(OLD) } catch { /* sin almacenamiento */ } }, [s])
  const legs = s.bets.flatMap(b => b.legs)
  /** Pone o quita una selección. Si ya está en cualquier apuesta, la quita de ahí;
   *  si no, la añade a la apuesta activa (o a una nueva), sustituyendo la que choque con ella. */
  const toggle = (l: any, clash: (x: any) => boolean = sameMarket(l)) => setS(st => {
    if (st.bets.some(b => b.legs.some(x => same(x, l)))) return tidy({ ...st, bets: st.bets.map(b => ({ ...b, legs: b.legs.filter(x => !same(x, l)) })) })
    let { bets, active } = st
    if (!bets.some(b => b.id === active)) { active = uid(); bets = [...bets, { id: active, legs: [] }] }
    return { active, bets: bets.map(b => b.id === active ? { ...b, legs: [...b.legs.filter(x => !clash(x)), l].slice(-MAX) } : b) }
  })
  /** Añade una apuesta entera (una propuesta) sin tocar las que ya hay. */
  const add = (xs: any[]) => setS(st => {
    const dup = st.bets.find(b => b.legs.length === xs.length && xs.every(l => b.legs.some(x => same(x, l))))
    if (dup) return st
    return { ...st, bets: [...st.bets, { id: uid(), legs: xs.slice(0, MAX) }].slice(-BETS) }
  })
  const edit = (id: string, f: (b: Bet) => Bet | null) => setS(st => tidy({ ...st, bets: st.bets.flatMap(b => b.id === id ? (f(b) ? [f(b)!] : []) : [b]) }))
  /** Saca una selección de su apuesta y la deja como simple aparte. */
  const alone = (id: string, l: any) => setS(st => {
    const i = st.bets.findIndex(b => b.id === id)
    const bets = st.bets.map(b => b.id === id ? { ...b, legs: b.legs.filter(x => !same(x, l)) } : b)
    bets.splice(i + 1, 0, { id: uid(), legs: [l] })
    return tidy({ ...st, bets })
  })
  const fresh = () => setS(st => { const e = st.bets.find(b => !b.legs.length); if (e) return { ...st, active: e.id }; const id = uid(); return { active: id, bets: [...st.bets, { id, legs: [] }].slice(-BETS) } })
  const value = { legs, bets: s.bets, active: s.active, toggle, add, edit, alone, fresh, focus: (id: string) => setS(st => ({ ...st, active: id })), open, setOpen, clear: () => setS({ bets: [], active: null }) }
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export const toLegs = (items: any[]) => items.map(l => ({ match_id: l.match.id, market: l.market, sel: l.sel, label: l.label, home: l.match.home.name, away: l.match.away.name, kickoff: l.match.kickoff }))

export function SlipBar() {
  const { legs, bets, setOpen, open } = useSlip()
  if (!legs.length || open) return null
  const n = bets.filter((b: Bet) => b.legs.length).length
  return <button onClick={() => setOpen(true)} className="fixed z-30 right-4 bottom-[calc(4.75rem+env(safe-area-inset-bottom))] md:bottom-6 bg-pitch text-white font-semibold rounded-full pl-4 pr-5 min-h-12 flex items-center gap-2 shadow-xl hover:bg-grass"><Icon n="link" />Mi boleto <span className="num">({n > 1 ? `${n} apuestas` : legs.length})</span></button>
}

const n = (v?: string) => parseFloat((v || '').replace(',', '.')) || 0

export function SlipPanel() {
  const { bets, active, open, setOpen, clear, fresh } = useSlip()
  const [msg, setMsg] = useState(''); const [totals, setTotals] = useState<Record<string, any>>({})
  useEffect(() => { if (!open) return; setMsg(''); const f = (e: any) => e.key === 'Escape' && setOpen(false); addEventListener('keydown', f); return () => removeEventListener('keydown', f) }, [open])
  if (!open) return null
  const full = bets.filter((b: Bet) => b.legs.length), many = bets.length > 1
  const staked = full.filter((b: Bet) => n(b.stake) > 0)
  const out = staked.reduce((a: number, b: Bet) => a + n(b.stake), 0)
  const back = staked.reduce((a: number, b: Bet) => a + n(b.stake) * (n(b.price) || totals[b.id]?.odds || totals[b.id]?.est || 0), 0)
  return <div className="fixed inset-0 z-50 bg-ink/45 flex items-end md:items-stretch justify-end" onClick={() => setOpen(false)}>
    <div role="dialog" aria-modal="true" aria-label="Mi boleto" className="drawer bg-bg w-full md:w-[29rem] max-h-[90dvh] md:max-h-none rounded-t-2xl md:rounded-none overflow-y-auto p-4 pb-[calc(1.25rem+env(safe-area-inset-bottom))] md:pt-6" onClick={e => e.stopPropagation()}>
      <div className="flex items-center justify-between mb-3"><h2>Mi boleto{full.length > 1 && <span className="block text-sm font-normal text-mute">{full.length} apuestas por separado</span>}</h2><Btn kind="ghost" className="!px-2" aria-label="Cerrar" autoFocus onClick={() => setOpen(false)}><Icon n="x" /></Btn></div>
      {msg && <Note className="mb-3">{msg}</Note>}
      {!full.length && !bets.length ? !msg && <p className="text-mute">Añade selecciones desde cualquier partido.</p> : <>
        <div className="space-y-3">{bets.map((b: Bet, i: number) => <BetCard key={b.id} b={b} i={i + 1} on={many && b.id === active} many={many} onDone={(t: string) => setMsg(t)} onTotals={(r: any) => setTotals(v => v[b.id] === r ? v : { ...v, [b.id]: r })} />)}</div>
        {full.length > 1 && staked.length > 0 && <p className="text-sm text-soft mt-3 num">En total apuestas {eur(out)}{back > 0 && <>; si acertaras todas te devolverían {eur(back)}</>}.</p>}
        <div className="flex flex-wrap gap-2 mt-4"><Btn onClick={fresh}><Icon n="plus" s={17} />Nueva apuesta aparte</Btn><Btn kind="ghost" onClick={clear}>Vaciar todo</Btn></div>
        <p className="text-[13px] text-mute mt-3">{many ? 'Lo que añadas desde un partido va a la apuesta marcada con «Aquí se añade». Cada apuesta se calcula y se guarda por separado.' : 'Para tener una combinada y alguna simple a la vez, pulsa «Aparte» en una selección o «Nueva apuesta aparte».'} Pizarra solo registra y analiza. No realiza apuestas.</p>
      </>}
    </div>
  </div>
}

function BetCard({ b, i, on, many, onDone, onTotals }: any) {
  const { edit, alone, toggle, focus } = useSlip()
  const [r, set] = useState<any>(null); const [err, setErr] = useState('')
  const key = JSON.stringify(b.legs.map((l: any) => [l.match_id, l.market, l.sel]))
  useEffect(() => {
    if (!b.legs.length) { set(null); onTotals(null); return }
    let ok = true; setErr('')
    api('/combos/evaluate', 'POST', { legs: b.legs.map(({ match_id, market, sel }: any) => ({ match_id, market, sel })) }).then(d => { if (ok) { set(d); onTotals(d) } }).catch(e => { if (ok) { setErr(e.message); set(null) } })
    return () => { ok = false }
  }, [key])
  const put = (k: 'stake' | 'price', v: string) => edit(b.id, (x: Bet) => ({ ...x, [k]: v }))
  const stake = n(b.stake), price = n(b.price), total = price || r?.odds || r?.est
  const save = async () => {
    setErr('')
    try { await api('/bets', 'POST', { legs: b.legs.map(({ match_id, market, sel }: any) => ({ match_id, market, sel })), stake, price: price || null, kind: b.legs.length > 1 ? 'combinada' : 'simple' }); edit(b.id, () => null); onDone(`${b.legs.length > 1 ? 'Combinada' : 'Simple'} guardada en tu historial.`) } catch (e: any) { setErr(e.message) }
  }
  const title = !b.legs.length ? 'Apuesta nueva' : b.legs.length > 1 ? `Combinada de ${b.legs.length}` : 'Simple'
  return <section aria-label={`Apuesta ${i}: ${title}`} className={`bg-panel rounded-xl p-3 border ${on ? 'border-pitch' : 'border-line'}`}>
    <div className="flex items-center gap-2 mb-1"><h3 className="flex-1 min-w-0 font-semibold">{many && <span className="text-mute font-normal">{i}. </span>}{title}</h3>
      {many && (on ? <span className="text-[13px] text-grass bg-turf rounded-full px-2.5 py-1 inline-flex items-center gap-1"><Icon n="check" s={14} />Aquí se añade</span> : <Btn kind="ghost" className="!min-h-9 !text-sm !px-2" onClick={() => focus(b.id)}>Añadir aquí</Btn>)}
      <Btn kind="ghost" className="!px-2 !min-h-9" aria-label={`Quitar la apuesta ${i}`} onClick={() => edit(b.id, () => null)}><Icon n="trash" s={17} /></Btn></div>
    {!b.legs.length ? <p className="text-sm text-mute py-2">Lo que añadas ahora desde cualquier partido irá a esta apuesta.</p> : <>
      <ul className="divide-y divide-line">{b.legs.map((l: any) => { const x = r?.legs?.find((q: any) => q.match.id === l.match_id && q.market === l.market && q.sel === l.sel); return <li key={l.match_id + l.market + l.sel} className="py-2 flex items-center gap-2"><div className="min-w-0 flex-1"><div className="font-medium leading-snug">{l.label}</div><div className="text-sm text-mute truncate">{l.home} - {l.away}</div></div><div className="text-right num text-sm leading-tight"><div>{x ? pct(x.prob, 1) : ''}</div><div className="text-mute">{x ? cuota(x) : ''}</div></div>{b.legs.length > 1 && <Btn kind="ghost" className="!px-2 !min-h-9 !text-[13px]" aria-label={`Apostar ${l.label} aparte, como simple`} onClick={() => alone(b.id, l)}>Aparte</Btn>}<Btn kind="ghost" className="!px-2" aria-label={'Quitar ' + l.label} onClick={() => toggle(l)}><Icon n="x" s={17} /></Btn></li> })}</ul>
      {r && <div className="mt-2 space-y-3">
        <Totals r={r} />
        <Correl r={r} />
        <div className="grid grid-cols-2 gap-3 pt-1"><Field label="Importe (opcional)"><Input inputMode="decimal" value={b.stake || ''} onChange={(e: any) => put('stake', e.target.value)} placeholder="0" /></Field><Field label="Cuota que te ofrecen"><Input inputMode="decimal" value={b.price || ''} onChange={(e: any) => put('price', e.target.value)} placeholder={r.odds ? num(r.odds) : 'Escríbela'} /></Field></div>
        {price > 1 && <p className="text-sm text-soft">{r.prob * price > 1 ? <>Paga más de los {num(r.fair)} que harían falta según Pizarra</> : <>Paga menos de los {num(r.fair)} que harían falta para que compense</>}: valor esperado <b className="num">{sgn(r.prob * price - 1)}</b>.</p>}
        {stake > 0 && total && <p className="text-sm text-soft">Devolvería {eur(stake * total)} si aciertas{!price && !r.odds ? ' (con la cuota aproximada)' : ''}. {r.prob < .5 ? <>Lo más probable ({pct(1 - r.prob)}) es perder los {eur(stake)}.</> : <>Hay un {pct(1 - r.prob)} de posibilidades de perder los {eur(stake)}.</>}</p>}
      </div>}
      {err && <Note kind="warn" className="mt-3">{err}</Note>}
      <Btn kind="main" className="w-full mt-3" disabled={!r} onClick={save}>Guardar {b.legs.length > 1 ? 'esta combinada' : 'esta simple'} en mi historial</Btn>
    </>}
  </section>
}

export const Totals = ({ r }: any) => <dl className="grid grid-cols-2 sm:grid-cols-4 gap-3 bg-well rounded-lg p-3 num">
  <div><dt className="text-[13px] text-mute">Acertarla</dt><dd className="text-xl font-semibold wide">{pct(r.prob, 1)}</dd><dd className="text-[12px] text-mute">entre {pct(r.range[0])} y {pct(r.range[1])}</dd></div>
  <div><dt className="text-[13px] text-mute">{r.odds ? 'Cuota total' : 'Cuota aproximada'}</dt><dd className="text-xl font-semibold wide">{r.odds ? num(r.odds) : '≈ ' + num(r.est)}</dd><dd className="text-[12px] text-mute">compensa desde {num(r.fair)}</dd></div>
  <div><dt className="text-[13px] text-mute">Valor esperado</dt><dd className="text-xl wide"><Ev v={r.ev ?? r.ev_est} className="!font-semibold" /></dd><dd className="text-[12px] text-mute">{r.ev_raw != null ? sgn(r.ev_raw) + ' sin corregir' : 'con la cuota aproximada'}</dd></div>
  <div><dt className="text-[13px] text-mute">Riesgo</dt><dd className={`text-xl font-semibold wide ${r.risk === 'Moderado' ? '' : 'text-warn'}`}>{r.risk}</dd><dd className="text-[12px] text-mute">falla {pct(1 - r.prob)} de las veces</dd></div>
</dl>
export const Correl = ({ r }: any) => <>{r.odds_note && <Note>{r.odds_note} La aproximada se calcula {r.est_real ? <>con las cuotas publicadas de cada selección ({r.est_books.join(' y ')})</> : <>con el margen habitual de las casas, porque falta alguna cuota</>}. La de tu casa puede ser distinta: escríbela abajo.</Note>}{r.correlations.map((c: any) => <Note key={c.match + c.legs.join()}><b className="font-semibold">{c.legs.length > 4 ? `Las ${c.legs.length} selecciones` : c.legs.join(' + ')}</b> ({c.match}). {c.text}</Note>)}{r.notes.map((t: string) => <Note key={t}>{t}</Note>)}</>
