import { createContext, useContext, useEffect, useState } from 'react'
import { api, eur, num, pct, sgn } from './lib'
import { Btn, Ev, Field, Icon, Input, Note, price as cuota } from './ui'

const Ctx = createContext<any>(null)
export const useSlip = () => useContext(Ctx)
const K = 'pizarra-boleto'
const read = () => { try { return JSON.parse(localStorage.getItem(K) || '[]').filter((l: any) => new Date(l.kickoff) > new Date()) } catch { return [] } }

export function SlipProvider({ children }: any) {
  const [legs, setLegs] = useState<any[]>(read); const [open, setOpen] = useState(false)
  useEffect(() => { try { localStorage.setItem(K, JSON.stringify(legs)) } catch { /* sin almacenamiento */ } }, [legs])
  const toggle = (l: any) => setLegs(v => v.some(x => x.match_id === l.match_id && x.market === l.market && x.sel === l.sel) ? v.filter(x => !(x.match_id === l.match_id && x.market === l.market)) : [...v.filter(x => !(x.match_id === l.match_id && x.market === l.market)), l].slice(-20))
  return <Ctx.Provider value={{ legs, toggle, set: setLegs, open, setOpen, clear: () => setLegs([]) }}>{children}</Ctx.Provider>
}

export const toLegs = (items: any[]) => items.map(l => ({ match_id: l.match.id, market: l.market, sel: l.sel, label: l.label, home: l.match.home.name, away: l.match.away.name, kickoff: l.match.kickoff }))

export function SlipBar() {
  const { legs, setOpen, open } = useSlip()
  if (!legs.length || open) return null
  return <button onClick={() => setOpen(true)} className="fixed z-30 right-4 bottom-[calc(4.75rem+env(safe-area-inset-bottom))] md:bottom-6 bg-pitch text-black font-semibold rounded-full pl-4 pr-5 min-h-12 flex items-center gap-2 shadow-xl hover:bg-grass"><Icon n="link" />Mi boleto <span className="num">({legs.length})</span></button>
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
  return <div className="fixed inset-0 z-50 bg-black/70 flex items-end md:items-stretch justify-end" onClick={() => setOpen(false)}>
    <div role="dialog" aria-modal="true" aria-label="Mi boleto" className="drawer bg-panel w-full md:w-[27rem] max-h-[90dvh] md:max-h-none rounded-t-2xl md:rounded-none overflow-y-auto p-4 pb-[calc(1.25rem+env(safe-area-inset-bottom))] md:pt-6" onClick={e => e.stopPropagation()}>
      <div className="flex items-center justify-between mb-3"><h2>Mi boleto</h2><Btn kind="ghost" className="!px-2" aria-label="Cerrar" autoFocus onClick={() => setOpen(false)}><Icon n="x" /></Btn></div>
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
        <p className="text-[13px] text-mute mt-3">Pizarra solo registra y analiza. No realiza apuestas.</p>
      </>}
    </div>
  </div>
}

export const Totals = ({ r }: any) => <dl className="grid grid-cols-2 sm:grid-cols-4 gap-3 bg-black rounded-lg p-3 num">
  <div><dt className="text-[13px] text-mute">Acertarla</dt><dd className="text-xl font-semibold wide">{pct(r.prob, 1)}</dd><dd className="text-[12px] text-mute">entre {pct(r.range[0])} y {pct(r.range[1])}</dd></div>
  <div><dt className="text-[13px] text-mute">{r.odds ? 'Cuota total' : 'Cuota aproximada'}</dt><dd className="text-xl font-semibold wide">{r.odds ? num(r.odds) : '≈ ' + num(r.est)}</dd><dd className="text-[12px] text-mute">compensa desde {num(r.fair)}</dd></div>
  <div><dt className="text-[13px] text-mute">Valor esperado</dt><dd className="text-xl wide"><Ev v={r.ev ?? r.ev_est} className="!font-semibold" /></dd><dd className="text-[12px] text-mute">{r.ev_raw != null ? sgn(r.ev_raw) + ' sin corregir' : 'con la cuota aproximada'}</dd></div>
  <div><dt className="text-[13px] text-mute">Riesgo</dt><dd className={`text-xl font-semibold wide ${r.risk === 'Moderado' ? '' : 'text-warn'}`}>{r.risk}</dd><dd className="text-[12px] text-mute">falla {pct(1 - r.prob)} de las veces</dd></div>
</dl>
export const Correl = ({ r }: any) => <>{r.odds_note && <Note>{r.odds_note} La aproximada se calcula {r.est_real ? <>con las cuotas publicadas de cada selección ({r.est_books.join(' y ')})</> : <>con el margen habitual de las casas, porque falta alguna cuota</>}. La de tu casa puede ser distinta: escríbela abajo.</Note>}{r.correlations.map((c: any) => <Note key={c.match + c.legs.join()}><b className="font-semibold">{c.legs.length > 4 ? `Las ${c.legs.length} selecciones` : c.legs.join(' + ')}</b> ({c.match}). {c.text}</Note>)}{r.notes.map((t: string) => <Note key={t}>{t}</Note>)}</>
