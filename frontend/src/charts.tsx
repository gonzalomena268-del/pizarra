import { useRef, useState } from 'react'
import { num, pct } from './lib'

/** Líneas con puntero y lectura en vivo. series: [{name,color,pts:[{x,y,label}]}] */
export function Lines({ series, h = 190, fmt = (v: number) => num(v), min, max, refY, refName, step = false }: any) {
  const [hov, set] = useState<any>(null); const ref = useRef<any>(null)
  const W = 640, L = 46, R = 14, T = 12, B = 26
  const all = series.flatMap((s: any) => s.pts); if (!all.length) return null
  const xs = all.map((p: any) => p.x), ys = all.map((p: any) => p.y).concat(refY != null ? [refY] : [])
  const x0 = Math.min(...xs), x1 = Math.max(...xs), lo = min ?? Math.min(...ys), hi = max ?? Math.max(...ys), pad = min != null ? 0 : (hi - lo || 1) * 0.12
  const X = (x: number) => L + ((x - x0) / (x1 - x0 || 1)) * (W - L - R), Y = (y: number) => T + (1 - (y - lo + pad) / (hi - lo + 2 * pad || 1)) * (h - T - B)
  const ticks = [0, 0.5, 1].map(t => lo + (hi - lo) * t)
  const move = (e: any) => {
    const b = ref.current.getBoundingClientRect(), x = ((e.clientX - b.left) / b.width) * W
    const near = all.reduce((a: any, p: any) => (Math.abs(X(p.x) - x) < Math.abs(X(a.x) - x) ? p : a)); set(near.x)
  }
  const at = (s: any) => step ? [...s.pts].reverse().find((p: any) => p.x <= hov) : s.pts.reduce((a: any, p: any) => (Math.abs(p.x - hov) < Math.abs(a.x - hov) ? p : a), s.pts[0])
  return <figure>
    {series.length > 1 && <Legend items={series} />}
    <div className="relative">
      <svg ref={ref} viewBox={`0 0 ${W} ${h}`} className="w-full touch-pan-y" onPointerMove={move} onPointerDown={move} onPointerLeave={() => set(null)} role="img" aria-label={series.map((s: any) => `${s.name}: de ${fmt(s.pts[0]?.y)} a ${fmt(s.pts.at(-1)?.y)}`).join('; ')}>
        {ticks.map(t => <g key={t}><line x1={L} x2={W - R} y1={Y(t)} y2={Y(t)} stroke="var(--color-line)" /><text x={L - 8} y={Y(t) + 4} textAnchor="end" fontSize="12" fill="var(--color-mute)">{fmt(t)}</text></g>)}
        {refY != null && <g><line x1={L} x2={W - R} y1={Y(refY)} y2={Y(refY)} stroke="var(--color-soft)" strokeWidth="1.5" strokeDasharray="6 4" /><text x={W - R} y={Y(refY) - 6} textAnchor="end" fontSize="12" fill="var(--color-soft)">{refName}</text></g>}
        {series.map((s: any) => <g key={s.name}><path d={s.pts.map((p: any, i: number) => i ? (step ? `H${X(p.x)}V${Y(p.y)}` : `L${X(p.x)},${Y(p.y)}`) : `M${X(p.x)},${Y(p.y)}`).join('')} fill="none" stroke={s.color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
          {s.pts.length > 0 && <circle cx={X(s.pts.at(-1).x)} cy={Y(s.pts.at(-1).y)} r="4.5" fill={s.color} stroke="var(--color-panel)" strokeWidth="2" />}</g>)}
        {hov != null && <g><line x1={X(hov)} x2={X(hov)} y1={T} y2={h - B} stroke="var(--color-mute)" />{series.map((s: any) => { const p = at(s); return p && <circle key={s.name} cx={X(p.x)} cy={Y(p.y)} r="5" fill={s.color} stroke="var(--color-panel)" strokeWidth="2" /> })}</g>}
        {[all.reduce((a: any, p: any) => p.x < a.x ? p : a), all.reduce((a: any, p: any) => p.x > a.x ? p : a)].map((p: any, i) => <text key={i} x={i ? W - R : L} y={h - 6} textAnchor={i ? 'end' : 'start'} fontSize="12" fill="var(--color-mute)">{p.label}</text>)}
      </svg>
      {hov != null && <div className="absolute top-0 pointer-events-none bg-raise rounded-lg px-3 py-2 text-sm shadow-lg" style={{ left: `${Math.min(Math.max((X(hov) / W) * 100, 16), 84)}%`, transform: 'translateX(-50%)' }}>
        {series.map((s: any) => { const p = at(s); return p && <div key={s.name} className="num whitespace-nowrap"><i className="inline-block w-2 h-2 rounded-full mr-1.5" style={{ background: s.color }} />{series.length > 1 && <span className="text-soft">{s.name} </span>}<b className="font-semibold">{fmt(p.y)}</b> <span className="text-mute">{p.label}</span></div> })}
      </div>}
    </div>
  </figure>
}
export const Legend = ({ items }: any) => <div className="flex flex-wrap gap-x-4 gap-y-1 mb-2 text-sm text-soft">{items.map((s: any) => <span key={s.name} className="inline-flex items-center gap-1.5"><i className="w-2.5 h-2.5 rounded-full" style={{ background: s.color }} />{s.name}</span>)}</div>

/** Calibración: lo pronosticado frente a lo ocurrido. */
export function Calib({ rows }: any) {
  const [h, set] = useState<any>(null); const S = 320, P = 38, q = (v: number) => P + v * (S - P - 12), y = (v: number) => S - P - v * (S - P - 12)
  if (!rows?.length) return null
  const mx = Math.max(...rows.map((r: any) => r.n))
  return <figure className="max-w-sm"><div className="relative"><svg viewBox={`0 0 ${S} ${S}`} className="w-full" role="img" aria-label="Probabilidad pronosticada frente a frecuencia real">
    {[0, 0.25, 0.5, 0.75, 1].map(t => <g key={t}><line x1={P} x2={S - 12} y1={y(t)} y2={y(t)} stroke="var(--color-line)" /><text x={P - 6} y={y(t) + 4} textAnchor="end" fontSize="11" fill="var(--color-mute)">{t * 100}</text><text x={q(t)} y={S - P + 16} textAnchor="middle" fontSize="11" fill="var(--color-mute)">{t * 100}</text></g>)}
    <line x1={q(0)} y1={y(0)} x2={q(1)} y2={y(1)} stroke="var(--color-soft)" strokeWidth="1.5" strokeDasharray="6 4" /><text x={q(0.97)} y={y(0.86)} textAnchor="end" fontSize="11" fill="var(--color-soft)">acierto ideal</text>
    <polyline points={rows.map((r: any) => `${q(r.p)},${y(r.real)}`).join(' ')} fill="none" stroke="var(--color-pitch)" strokeWidth="2" />
    {rows.map((r: any) => <circle key={r.p} cx={q(r.p)} cy={y(r.real)} r={4 + 4 * Math.sqrt(r.n / mx)} fill="var(--color-pitch)" stroke="var(--color-panel)" strokeWidth="2" onPointerEnter={() => set(r)} onPointerDown={() => set(r)} onPointerLeave={() => set(null)} />)}
    <text x={(S + P) / 2} y={S - 5} textAnchor="middle" fontSize="12" fill="var(--color-soft)">% pronosticado</text><text x={P} y={10} fontSize="12" fill="var(--color-soft)">% que ocurrió</text>
  </svg>{h && <div className="absolute top-2 left-14 bg-raise rounded-lg px-3 py-2 text-sm num pointer-events-none">Pronosticado {pct(h.p, 1)}, ocurrió {pct(h.real, 1)}<br /><span className="text-mute">{h.n.toLocaleString('es-ES')} casos</span></div>}</div></figure>
}

/** Comparación de dos equipos en una métrica: barras enfrentadas desde el centro. */
export function Duel({ label, a, b, fmt = (v: any) => num(v), note }: any) {
  const m = Math.max(Math.abs(a ?? 0), Math.abs(b ?? 0)) || 1
  const side = (v: any, c: string, r: boolean) => <div className={`flex items-center gap-2 ${r ? '' : 'flex-row-reverse'}`}><span className="flex-1 h-2 bg-well rounded-sm flex" style={{ justifyContent: r ? 'flex-start' : 'flex-end' }}>{v != null && <span className={`h-2 ${c} ${r ? 'rounded-r' : 'rounded-l'}`} style={{ width: (Math.abs(v) / m) * 100 + '%' }} />}</span><span className={`num w-14 text-sm font-medium ${r ? 'text-right' : ''} ${v == null ? 'text-mute !text-xs' : ''}`}>{v == null ? 'Sin dato' : fmt(v)}</span></div>
  return <div className="py-1.5" title={note}><div className="text-center text-[13px] text-mute">{label}</div><div className="grid grid-cols-2 gap-1">{side(a, 'bg-pitch', false)}{side(b, 'bg-away', true)}</div></div>
}
export const HBar = ({ rows, fmt = (v: any) => pct(v, 1) }: any) => { const m = Math.max(...rows.map((r: any) => r.v || 0)) || 1; return <div className="space-y-2">{rows.map((r: any) => <div key={r.k} className="grid grid-cols-[9rem_1fr_4rem] items-center gap-2 text-sm"><span className="truncate text-soft">{r.k}</span><span className="h-2.5"><span className="block h-2.5 bg-pitch rounded-r" style={{ width: (r.v / m) * 100 + '%' }} /></span><span className="num text-right">{fmt(r.v)}</span></div>)}</div> }
