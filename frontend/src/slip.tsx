import { createContext, useContext, useEffect, useState } from 'react'
import { api, eur, num, pct, sgn } from './lib'
import { Btn, Ev, Field, Icon, Input, Note, price as cuota } from './ui'

const Ctx = createContext<any>(null)
export const useSlip = () => useContext(Ctx)
const K = 'pizarra-boleto', MAX = 20
const live = (l: any) => new Date(l.kickoff) > new Date()
const same = (a: any, b: any) => a.match_id === b.match_id && a.market === b.market && a.sel === b.sel
const sameMarket = (l: any) => (x: any) => x.match_id === l.match_id && x.market === l.market
const read = () => {
  try {
    const many = JSON.parse(localStorage.getItem('pizarra-boletos') || 'null')   // versión que separaba apuestas
    const xs: any[] = many?.bets ? many.bets.flatMap((b: any) => b.legs) : JSON.parse(localStorage.getItem(K) || '[]')
    return xs.filter(live).filter((l, i) => xs.findIndex(x => same(x, l)) === i).slice(-MAX)
  } catch { return [] }
}

export function SlipProvider({ children }: any) {
  const [legs, setLegs] = useState<any[]>(read); const [open, setOpen] = useState(false)
  useEffect(() => { try { localStorage.setItem(K, JSON.stringify(legs)); localStorage.removeItem('pizarra-boletos') } catch { /* sin almacenamiento */ } }, [legs])
  /** Todo va a una sola apuesta. Una selección que choca con otra del mismo mercado la sustituye. */
  const toggle = (l: any, clash: (x: any) => boolean = sameMarket(l)) => setLegs(v => v.some(x => same(x, l)) ? v.filter(x => !same(x, l)) : [...v.filter(x => !clash(x)), l].slice(-MAX))
  /** Suma las selecciones de una propuesta a lo que ya hay en el boleto, sin borrar nada. */
  const add = (xs: any[]) => setLegs(v => { let out = v; for (const l of xs) if (!out.some(x => same(x, l))) out = [...out.filter(x => !sameMarket(l)(x)), l]; return out.slice(-MAX) })
  return <Ctx.Provider value={{ legs, toggle, add, open, setOpen, clear: () => setLegs([]) }}>{children}</Ctx.Provider>
}

export const toLegs = (items: any[]) => items.map(l => ({ match_id: l.match.id, market: l.market, sel: l.sel, label: l.label, home: l.match.home.name, away: l.match.away.name, kickoff: l.match.kickoff }))

export function SlipBar() {
  const { legs, setOpen, open } = useSlip()
  if (!legs.length || open) return null
  return <button onClick={() => setOpen(true)} className="fixed z-30 right-4 bottom-[calc(4.75rem+env(safe-area-inset-bottom))] md:bottom-6 bg-pitch text-white font-semibold rounded-full pl-4 pr-5 min-h-12 flex items-center gap-2 shadow-xl hover:bg-grass"><Icon n="link" />Mi boleto <span className="num">({legs.length})</span></button>
}

export function SlipPanel() {
  const { legs, toggle, open, setOpen, clear } = useSlip()
  const [r, set] = useState<any>(null); const [err, setErr] = useState(''); const [stake, setStake] = useState(''); const [price, setPrice] = useState(''); const [msg, setMsg] = useState('')
  const key = JSON.stringify(legs.map((l: any) => [l.match_id, l.market, l.sel]))
  useEffect(() => {
    if (!open || !legs.length) return
    let on = true; setErr(''); setMsg('')
    api('/combos/evaluate', 'POST', { legs: legs.map(({ match_id, market, sel }: any) => ({ match_id, market, sel })) }).then(d => on && set(d)).catch(e => { if (on) { setErr(e.message); set(null) } })
    return () => { on = false }
  }, [key, open])
  useEffect(() => { if (!open) return; const f = (e: any) => e.key === 'Escape' && setOpen(false); addEventListener('keydown', f); return () => removeEventListener('keydown', f) }, [open])
  if (!open) return null
  const n = (v: string) => parseFloat(v.replace(',', '.')) || 0
  const total = n(price) || r?.odds
  const save = async () => {
    setErr('')
    try { await api('/bets', 'POST', { legs: legs.map(({ match_id, market, sel }: any) => ({ match_id, market, sel })), stake: n(stake), price: n(price) || null, kind: legs.length > 1 ? 'combinada' : 'simple' }); clear(); setStake(''); setPrice(''); setMsg('Guardado en tu historial.') } catch (e: any) { setErr(e.message) }
  }
  return <div className="fixed inset-0 z-50 bg-ink/45 flex items-end md:items-stretch justify-end" onClick={() => setOpen(false)}>
    <div role="dialog" aria-modal="true" aria-label="Mi boleto" className="drawer bg-panel w-full md:w-[27rem] max-h-[90dvh] md:max-h-none rounded-t-2xl md:rounded-none overflow-y-auto p-4 pb-[calc(1.25rem+env(safe-area-inset-bottom))] md:pt-6" onClick={e => e.stopPropagation()}>
      <div className="flex items-center justify-between mb-3"><h2>Mi boleto{legs.length > 0 && <span className="block text-sm font-normal text-mute">{legs.length > 1 ? `Una sola combinada de ${legs.length} selecciones` : 'Apuesta simple'}</span>}</h2><Btn kind="ghost" className="!px-2" aria-label="Cerrar" autoFocus onClick={() => setOpen(false)}><Icon n="x" /></Btn></div>
      {msg && <Note className="mb-3">{msg}</Note>}
      {!legs.length ? !msg && <p className="text-mute">Añade selecciones desde cualquier partido.</p> : <>
        <ul className="divide-y divide-line">{legs.map((l: any, i: number) => { const x = r?.legs?.find((q: any) => q.match.id === l.match_id && q.market === l.market && q.sel === l.sel); return <li key={i} className="py-2.5 flex items-center gap-3"><div className="min-w-0 flex-1"><div className="font-medium">{l.label}</div><div className="text-sm text-mute truncate">{l.home} - {l.away}</div></div><div className="text-right num text-sm"><div>{x ? pct(x.prob, 1) : ''}</div><div className="text-mute">{x ? 'cuota ' + cuota(x) : ''}</div></div><Btn kind="ghost" className="!px-2" aria-label={'Quitar ' + l.label} onClick={() => toggle(l)}><Icon n="x" s={17} /></Btn></li> })}</ul>
        {r && <div className="mt-3 space-y-3">
          <Totals r={r} />
          <Correl r={r} />
          <div className="grid grid-cols-2 gap-3 pt-1"><Field label="Importe (opcional)"><Input inputMode="decimal" value={stake} onChange={(e: any) => setStake(e.target.value)} placeholder="0" /></Field><Field label="Cuota que te ofrecen"><Input inputMode="decimal" value={price} onChange={(e: any) => setPrice(e.target.value)} placeholder={r.odds ? num(r.odds) : 'Escríbela'} /></Field></div>
          {n(price) > 1 && <p className="text-sm text-soft">{r.prob * n(price) > 1 ? <>Paga más de los {num(r.fair)} que harían falta según Pizarra</> : <>Paga menos de los {num(r.fair)} que harían falta para que compense</>}: valor esperado <b className="num">{sgn(r.prob * n(price) - 1)}</b>.</p>}
          {n(stake) > 0 && total && <p className="text-sm text-soft">Devolvería {eur(n(stake) * total)} si aciertas. {r.prob < .5 ? <>Lo más probable ({pct(1 - r.prob)}) es perder los {eur(n(stake))}.</> : <>Hay un {pct(1 - r.prob)} de posibilidades de perder los {eur(n(stake))}.</>}</p>}
        </div>}
        {err && <Note kind="warn" className="mt-3">{err}</Note>}
        <div className="flex gap-2 mt-4"><Btn kind="main" className="flex-1" disabled={!r} onClick={save}>Guardar en mi historial</Btn><Btn onClick={clear}>Vaciar</Btn></div>
        <p className="text-[13px] text-mute mt-3">Todo lo que añadas, desde un partido o desde una propuesta, se suma a esta apuesta. Pizarra solo registra y analiza. No realiza apuestas.</p>
      </>}
    </div>
  </div>
}

export const Totals = ({ r }: any) => <dl className="grid grid-cols-2 sm:grid-cols-4 gap-3 bg-well rounded-lg p-3 num">
  <div><dt className="text-[13px] text-mute">Acertarla</dt><dd className="text-xl font-semibold wide">{pct(r.prob, 1)}</dd><dd className="text-[12px] text-mute">entre {pct(r.range[0])} y {pct(r.range[1])}</dd></div>
  <div><dt className="text-[13px] text-mute">{r.odds ? 'Cuota total' : 'Cuota aproximada'}</dt><dd className="text-xl font-semibold wide">{r.odds ? num(r.odds) : '≈ ' + num(r.est)}</dd><dd className="text-[12px] text-mute">compensa desde {num(r.fair)}</dd></div>
  <div><dt className="text-[13px] text-mute">Valor esperado</dt><dd className="text-xl wide"><Ev v={r.ev ?? r.ev_est} className="!font-semibold" /></dd><dd className="text-[12px] text-mute">{r.ev_raw != null ? sgn(r.ev_raw) + ' sin corregir' : 'con la cuota aproximada'}</dd></div>
  <div><dt className="text-[13px] text-mute">Riesgo</dt><dd className={`text-xl font-semibold wide ${r.risk === 'Moderado' ? '' : 'text-warn'}`}>{r.risk}</dd><dd className="text-[12px] text-mute">falla {pct(1 - r.prob)} de las veces</dd></div>
</dl>
export const Correl = ({ r }: any) => <>{r.odds_note && <Note>{r.odds_note} La aproximada se calcula {r.est_real ? <>con las cuotas publicadas de cada selección ({r.est_books.join(' y ')})</> : <>con el margen habitual de las casas, porque falta alguna cuota</>}. La de tu casa puede ser distinta: escríbela abajo.</Note>}{r.correlations.map((c: any) => <Note key={c.match + c.legs.join()}><b className="font-semibold">{c.legs.length > 4 ? `Las ${c.legs.length} selecciones` : c.legs.join(' + ')}</b> ({c.match}). {c.text}</Note>)}{r.notes.map((t: string) => <Note key={t}>{t}</Note>)}</>
