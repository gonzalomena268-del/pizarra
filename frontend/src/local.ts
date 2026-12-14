// Versión sin servidor: responde a las mismas rutas que la API con los archivos publicados por GitHub,
// los marcadores en directo de ESPN y lo que el usuario guarda en este dispositivo.
import { ApiError } from './lib'
import { gauss, hit, maskOf, NSIM, player, playerRows, rng, samePrice, samplePlayers, simulate, value } from './sim'
export { cdf, hit, ppf } from './sim'

const BASE = import.meta.env.BASE_URL + 'd/'
const rd = (v: number, n = 4) => Math.round(v * 10 ** n) / 10 ** n
const es = (v: number, n = 1) => v.toFixed(n).replace('.', ',')
const now = () => Date.now()
const ms = (s: string) => Date.parse(s)
const fail = (m: string, s = 409): never => { throw new ApiError(m, s) }

// ------------------------------------------------------------------ guardado en el dispositivo
const K = 'pizarra:'
const get = (k: string, d: any) => { try { const v = localStorage.getItem(K + k); return v ? JSON.parse(v) : d } catch { return d } }
const put = (k: string, v: any) => { try { localStorage.setItem(K + k, JSON.stringify(v)) } catch { fail('El dispositivo no deja guardar datos. Comprueba que no estás en navegación privada.', 507) } }
const STORES = ['ajustes', 'apuestas', 'cuotas', 'avisos']
export const backup = () => JSON.stringify({ app: 'pizarra', version: 1, fecha: new Date().toISOString(), ...Object.fromEntries(STORES.map(k => [k, get(k, null)])) })
export function restore(txt: string) {
  let d: any; try { d = JSON.parse(txt) } catch { fail('Ese archivo no es una copia de Pizarra.') }
  if (d?.app !== 'pizarra' || (d.apuestas && !Array.isArray(d.apuestas))) fail('Ese archivo no es una copia de Pizarra.')
  for (const k of STORES) if (d[k] != null) put(k, d[k])
}

// ------------------------------------------------------------------ archivos publicados
let snap: any = null, snapAt = 0, loading: Promise<any> | null = null
const files = new Map<string, Promise<any>>()
async function json(path: string, v?: string) {
  let r: Response
  try { r = await fetch(BASE + path + (v ? '?v=' + encodeURIComponent(v) : ''), { cache: v ? 'default' : 'no-store' }) } catch { throw new ApiError('No hay conexión a internet. Los datos no se guardan para no mostrarte información antigua como si fuera actual.', 0) }
  if (r.status === 404) return null
  if (!r.ok) throw new ApiError('No se han podido cargar los datos. Inténtalo en unos minutos.', r.status)
  return r.json()
}
async function S(): Promise<any> {
  if (snap && now() - snapAt < 300000) return snap
  return loading ??= (async () => {
    try {
      const meta = await json('meta.json')
      if (!meta) throw new ApiError('Los datos todavía se están preparando. La primera vez puede tardar una hora.', 503)
      if (snap?.meta.generated_at !== meta.generated_at) {
        const p = await json('partidos.json', meta.generated_at)
        const comps = Object.fromEntries(meta.catalog.comps.map((c: any) => [c.code, c]))
        const names = Object.fromEntries(meta.catalog.markets.map((m: any) => [m.code, m]))
        const items = p.items.map((m: any) => ({ ...m, comp: comps[m.comp], home: p.teams[m.home], away: p.teams[m.away], hg: m.hg ?? null, ag: m.ag ?? null }))
        files.clear(); snap = { meta, items, comps, names, by: new Map(items.map((m: any) => [m.id, m])) }
      }
      snapAt = now(); return snap
    } catch (e) { if (snap) return snap; throw e } finally { loading = null }
  })()
}
async function file(path: string) {
  const s = await S()
  if (!files.has(path)) { const p = json(path, s.meta.generated_at); files.set(path, p); p.catch(() => files.delete(path)) }
  return files.get(path)
}
export const published = async () => (await S()).meta.generated_at

// ------------------------------------------------------------------ directo (ESPN, desde el propio dispositivo)
const live = new Map<string, any>(), asked = new Map<string, number>()
let liveAt: string | null = null
export function parse(e: any) {
  const c = e.competitions[0], side = (x: string) => c.competitors.find((q: any) => q.homeAway === x), h = side('home'), a = side('away')
  if (!h || !a) return null
  const n = e.status.type.name
  const st = /POSTPONED|CANCELED|ABANDONED|SUSPENDED|FORFEIT/.test(n) ? 'postponed' : ({ pre: 'scheduled', in: 'live', post: 'finished' } as any)[e.status.type.state] || 'scheduled'
  const extra = (e.status.period ?? 2) > 2 || /PEN|AET/.test(n)
  const g = (x: any) => (st === 'live' || st === 'finished') && /^\d+$/.test(x.score ?? '') ? +x.score : null
  const o: any = { espn: e.id, kickoff: new Date(e.date).toISOString(), status: st, minute: st === 'live' ? e.status.type.shortDetail : null, hg: g(h), ag: g(a) }
  if (extra) {   // los pronósticos se liquidan a 90 minutos
    const gs = (c.details || []).filter((d: any) => d.scoringPlay && !d.shootout).map((d: any) => ({ min: parseInt(d.clock?.displayValue), h: d.team?.id === h.team.id }))
    if (st === 'finished') { if (gs.length === (o.hg ?? 0) + (o.ag ?? 0)) { o.hg = gs.filter((x: any) => x.h && x.min <= 90).length; o.ag = gs.filter((x: any) => !x.h && x.min <= 90).length } else o.nosettle = true }
  }
  return o
}
const day = (t: number) => new Date(t).toISOString().slice(0, 10).replace(/-/g, '')
async function refreshLive(s: any, ms_: any[]) {
  const q = new Set<string>()
  for (const m of ms_) {
    const t = ms(m.kickoff), l = live.get(m.espn)
    if (!m.espn || m.status === 'finished' || m.status === 'postponed' || l?.status === 'finished' || t > now() + 300000 || t < now() - 3 * 864e5) continue
    q.add(m.comp.code + '|' + day(t - 5 * 36e5)); q.add(m.comp.code + '|' + day(t))
  }
  await Promise.all([...q].filter(k => now() - (asked.get(k) ?? 0) > 40000).map(async k => {
    asked.set(k, now()); const [c, d] = k.split('|')
    try {
      const r = await fetch(`https://site.api.espn.com/apis/site/v2/sports/soccer/${s.meta.espn[c]}/scoreboard?dates=${d}&limit=400`)
      if (!r.ok) return
      for (const e of (await r.json()).events || []) { const p = parse(e); if (p) live.set(p.espn, p) }
      liveAt = new Date().toISOString()
    } catch { /* sin directo: se mantiene el último dato publicado, con su hora */ }
  }))
}
function view(m: any) {
  const l = m.espn && m.status !== 'finished' ? live.get(m.espn) : null
  const x = l ? { ...m, kickoff: l.kickoff, status: l.status, minute: l.minute, hg: l.hg, ag: l.ag, nosettle: l.nosettle } : { ...m }
  if (x.status !== 'scheduled' || ms(x.kickoff) <= now()) { delete x.p; delete x.q; delete x.xg; delete x.nodata }
  return x
}
const times = (s: any) => ({ ...s.meta.times, live_at: liveAt ?? s.meta.times.live_at })

// ------------------------------------------------------------------ ajustes
const prefs = (s: any) => { const a = get('ajustes', {}); return { ...s.meta.defaults, ...a, limits: { ...s.meta.defaults.limits, ...a.limits } } }
function range(s: any, start: string, end: string, comps: string, max: number) {
  const a = ms(start), b = ms(end)
  if (!(b > a) || b - a > max * 864e5 + 36e5) fail('Intervalo de fechas no válido.', 422)
  const c = new Set(comps ? comps.split(',') : prefs(s).comps)
  return s.items.map(view).filter((m: any) => ms(m.kickoff) >= a && ms(m.kickoff) < b && c.has(m.comp.code))
}

// ------------------------------------------------------------------ selecciones con cuota y valor
const manual = (id: any) => get('cuotas', []).filter((o: any) => o.match_id === +id)
const MIN_CONF: any = { bajo: 65, medio: 50, alto: 0 }
async function dayOf(m: any) { return (await file('dia/' + new Date(ms((await S()).by.get(m.id)?.kickoff ?? m.kickoff)).toISOString().slice(0, 10) + '.json'))?.[m.id] ?? null }
function oddsOf(d: any, id: any) {
  const o = d.odds.map(([book, market, sel, price, source, at, e]: any) => ({ book, market, sel, price, source, at, es: !!e, manual: false }))
  for (const x of manual(id)) o.push({ ...x, source: 'manual', manual: true, es: true })
  return o.map((x: any) => { const h = (now() - ms(x.at)) / 36e5; return { ...x, age_h: rd(h, 1), stale: h > 24 } }).filter((x: any) => x.manual || x.age_h <= 96)
}
const TEAM_MARGIN = 1.06      // margen habitual por selección en los mercados de partido
/** La mejor cuota vigente de las casas elegidas. Una de hace más de 24 h solo vale si ninguna casa paga hoy claramente menos. */
function bestPrice(xs: any[], esOnly: boolean) {
  const top = (q: any[]) => q.reduce((a, o) => !a || o.price > a.price ? o : a, null), ok = xs.filter(o => o.es || !esOnly), fresh = ok.filter(o => o.manual || !o.stale)
  if (fresh.length || !ok.length) return top(fresh)
  const old = top(ok), cur = top(xs.filter(o => !o.stale)); return cur && cur.price < .97 * old.price ? cur : old
}
function rowsOf(s: any, m: any, d: any, esOnly: boolean) {
  const by = new Map<string, any[]>(), adj = s.meta.ev_adj || { a: 0, b: 1 }
  for (const o of oddsOf(d, m.id)) { const k = o.market + '|' + o.sel; by.set(k, [...(by.get(k) || []), o]) }
  return d.rows.map(([market, sel, prob, pm, lo, hi, q, label, rs, ks]: any) => {
    const l = by.get(market + '|' + sel) || [], o = bestPrice(l, esOnly), e = o || bestPrice(l, false), p = Math.min(Math.max(prob, .001), .999), raw = o ? p * o.price - 1 : null
    const risks = ks.map((i: number) => d.txt[i])
    if (o && o.age_h > 24) risks.unshift(`Cuota publicada hace ${es(o.age_h, 0)} horas: compruébala antes de decidir, puede haber cambiado.`)
    return { market, sel, prob, prob_model: pm, range: [lo, hi], fair: rd(1 / p, 2), est: e?.price ?? rd(Math.max(1 / (p * TEAM_MARGIN), 1.01), 2), est_book: e?.book ?? null, est_at: e?.at ?? null, ev_est: e ? rd(Math.min(p * e.price - 1, adj.a + adj.b * (p * e.price - 1))) : null, odds: o?.price ?? null, book: o?.book ?? null, odds_at: o?.at ?? null, odds_stale: o?.stale ?? null, odds_age_h: o?.age_h ?? null, odds_manual: o?.manual ?? null,
      implied: o ? rd(1 / o.price) : null, implied_fair: q, edge: o ? rd(p - 1 / o.price) : null, edge_fair: q ? rd(p - q) : null, ev_raw: raw == null ? null : rd(raw), ev: raw == null ? null : rd(Math.min(raw, adj.a + adj.b * raw)),
      confidence: d.conf[market], label, market_name: s.names[market].name, reasons: rs.map((i: number) => d.txt[i]), risks: risks.slice(0, 5), match: m }
  })
}
async function rowsFor(s: any, list: any[]) {
  const pf = prefs(s), rows: any[] = [], skipped: number[] = []; let analyzed = 0
  const open = list.filter(m => m.status === 'scheduled' && ms(m.kickoff) > now())
  await Promise.all([...new Set(open.map(m => s.by.get(m.id).kickoff.slice(0, 10)))].map(k => dayOf({ id: -1, kickoff: k + 'T12:00:00Z' }).catch(e => { throw e })))
  for (const m of open) { const d = await dayOf(m); if (d) { analyzed++; rows.push(...rowsOf(s, m, d, pf.es_only)) } else skipped.push(m.id) }
  return { rows, skipped, analyzed, matches: open.length, pf }
}
const allowed = (x: any, pf: any, need = false) => !pf.markets.includes(x.market) || x.confidence.score < (MIN_CONF[pf.max_risk] ?? 0) ? false : x.odds == null ? !need : pf.min_odds <= x.odds && x.odds <= pf.max_odds
function category(x: any) {
  const { prob: p, ev } = x, low = x.confidence.level === 'Baja', c: string[] = []
  if (p >= .62 && p <= .93 && !low && (ev == null || ev > -.08)) c.push('conservadora')
  if (ev != null && p >= .42 && p < .68 && ev > -.05) c.push('equilibrada')
  if (ev != null && p < .42 && ev > -.05) c.push('riesgo')
  if (ev != null && ev >= .01 && !low) c.push('valor')
  return c
}
const BANDS: any = { conservadora: [.62, .95], equilibrada: [.42, .68], riesgo: [.08, .42] }
const worth = (x: any) => x.ev_est ?? -.12      // sin ninguna cuota publicada, el valor con el margen habitual
const near = (rows: any[], band: number[], pf: any) => rows.filter(x => worth(x) > -.15 && x.prob >= band[0] && x.prob <= band[1] && allowed(x, pf) && x.est >= pf.min_odds && x.est <= pf.max_odds).sort((a, b) => worth(b) - worth(a))
/** Otras selecciones del mismo partido con un riesgo parecido, tres por tipo como mucho. */
function extras(s: any, rows: any[], main: any, band: number[], pf: any, n = 8) {
  const G = s.meta.catalog.groups, grp = (m: string) => Object.keys(G).find(g => G[g].includes(m))!, by: any = { [grp(main.market)]: 1 }, out: any[] = []
  for (const x of near(rows, band, pf)) {
    const g = grp(x.market); if (x === main || (by[g] || 0) >= 3) continue
    by[g] = (by[g] || 0) + 1; out.push(x); if (out.length === n) break
  }
  return out
}
/** Apuestas de jugadores de ese partido ya elegidas al publicar. */
const playersOf = async (m: any, k: string) => ((await dayOf(m))?.pl?.[k] || []).map(([market, sel, label, prob, est, est_book, odds]: any) => ({ market, sel, label, prob, est, est_book, odds }))
const perMatch = (rows: any[]) => { const m = new Map<number, any[]>(); for (const x of rows) { const l = m.get(x.match.id); if (l) l.push(x); else m.set(x.match.id, [x]) } return m }
async function singles(s: any, list: any[]) {
  const { rows, skipped, analyzed, matches, pf } = await rowsFor(s, list), res: any = {}, every = perMatch(rows)
  const names: any = { conservadora: 'Conservadora', equilibrada: 'Equilibrada', riesgo: 'Riesgo elevado', valor: 'Posible valor' }
  for (const cat of Object.keys(names)) {
    const best = new Map<number, any>(), con = cat === 'conservadora'
    const key = (x: any) => con ? (x.odds != null ? 10 : 0) + x.prob * (.5 + x.confidence.score / 200) : x.ev
    for (const x of rows) if (allowed(x, pf) && category(x).includes(cat)) { const b = best.get(x.match.id); if (!b || key(x) > key(b)) best.set(x.match.id, x) }
    const band = BANDS[cat], rest = band ? [...every].filter(([i]) => !best.has(i)).map(([, l]) => near(l, band, pf)[0]).filter(Boolean).sort((a, b) => worth(b) - worth(a)) : []
    // los partidos sin ninguna selección que cumpla del todo muestran la que más se acerca, al final de la lista
    res[cat] = await Promise.all([...[...best.values()].sort((a, b) => con ? b.prob - a.prob : b.ev - a.ev).slice(0, 25), ...rest].map(async x => ({ ...x, more: band ? extras(s, every.get(x.match.id)!, x, band, pf) : [], players: band ? await playersOf(x.match, cat) : [] })))
  }
  return { categories: res, names, matches, analyzed, skipped, sources: times(s), ev_adj: s.meta.ev_adj }
}
async function ranking(s: any, list: any[]) {
  const { rows, analyzed, matches, pf } = await rowsFor(s, list)
  const xs = rows.filter(x => allowed(x, pf, true) && x.confidence.level !== 'Baja' && x.ev > -.06).map(x => {
    const ev = Math.min(Math.max((x.ev + .06) / .09, 0), 1), c = x.confidence, w = x.range[1] - x.range[0]
    const raw = [25 * x.prob, 35 * ev, 15 * c.data, 15 * c.reliability, 10 * Math.max(0, 1 - w / .3)].map(v => rd(v, 1))
    return { ...x, score: rd(raw.reduce((a, b) => a + b, 0), 1), score_parts: Object.fromEntries(['Probabilidad', 'Valor esperado', 'Calidad de datos', 'Fiabilidad histórica', 'Estabilidad'].map((k, i) => [k, raw[i]])) }
  }).sort((a, b) => b.score - a.score)
  const every = perMatch(rows), seen = new Set(), items = await Promise.all(xs.filter(x => !seen.has(x.match.id) && seen.add(x.match.id)).slice(0, 10).map(async x => ({ ...x, more: extras(s, every.get(x.match.id)!, x, [.25, .95], pf), players: await playersOf(x.match, 'todas') })))
  return { items, matches, analyzed, positive: items.filter(x => x.ev > 0).length, sources: times(s), ev_adj: s.meta.ev_adj }
}

// ------------------------------------------------------------------ probabilidad conjunta
const sdOf = (x: any) => { const p = Math.min(Math.max(x.prob, 1e-4), 1 - 1e-4), hi = Math.min(Math.max(x.range[1], 1e-4), 1 - 1e-4), L = (q: number) => Math.log(q / (1 - q)); return Math.max((L(hi) - L(p)) / 1.28, 0) }
const RARE = 60      // con menos aciertos simulados que estos, contar es demasiado impreciso
/** Probabilidad conjunta de muchas selecciones: el producto, corregido por la relación que hay entre cada pareja. */
function rare(ms_: Uint8Array[], base: number) {
  const q = ms_.map(m => Math.max(m.reduce((a, v) => a + v, 0) / NSIM, 1e-4)); let r = 0
  for (let i = 0; i < ms_.length; i++) for (let j = 0; j < i; j++) { let n = 0; for (let k = 0; k < NSIM; k++) n += ms_[i][k] & ms_[j][k]; if (!n) return 0; r += Math.log(n / NSIM / (q[i] * q[j])) }
  return base * Math.exp(Math.min(Math.max(r, -3), 3))
}
async function describe(s: any, xs: any[]) {
  const by = new Map<number, any[]>(); for (const x of xs) by.set(x.match.id, [...(by.get(x.match.id) || []), x])
  const r = rng(11), noise = new Float64Array(4000).fill(1), cors: any[] = []; let p = 1, est = 1
  for (const [id, ls] of by) {
    let pj = ls[0].prob, ej = ls[0].est
    if (ls.length > 1) {
      const f = await file(`m/${id}.json`), sim = f?.prediction?.sim; if (!sim) fail('No se puede calcular esa combinación ahora mismo.')
      const g = simulate(id, sim, s.meta), ids = [...new Set(ls.map(x => x.player).filter(Boolean))] as number[], b = f.bl?.data, pl = ids.length ? samplePlayers(g, b, ids, sim.mk, id) : null
      const ms_ = ls.map(x => maskOf(x.market, x.sel, g, pl)); let n = 0
      for (let i = 0; i < NSIM; i++) if (ms_.every(m => m[i])) n++
      pj = n >= RARE ? n / NSIM : rare(ms_, pl ? ls.reduce((a, _, i) => a * Math.max(ms_[i].reduce((q, v) => q + v, 0) / NSIM, 1e-4), 1) : ls.reduce((a, x) => a * x.prob, 1))
      // la simulación aporta la relación entre selecciones; cada probabilidad suelta es la ya calibrada
      if (pl) pj = Math.min(ls.reduce((a, x, i) => a * x.prob / Math.max(ms_[i].reduce((q, v) => q + v, 0) / NSIM, 1e-4), pj), ...ls.map(x => x.prob))
      const nv = ls.reduce((a, x) => a * x.prob, 1); ej = samePrice(ls.map(x => x.est), nv, pj); const d = nv ? pj / nv - 1 : 0
      cors.push({ match: `${ls[0].match.home.name} - ${ls[0].match.away.name}`, legs: ls.map(x => x.label), joint: rd(pj, 6), naive: rd(nv, 6), text: pj <= 0 ? 'No pueden cumplirse a la vez.' : `Correlación ${d > .02 ? 'positiva' : d < -.02 ? 'negativa' : 'casi nula'}: juntas aciertan un ${es(100 * pj, pj < .01 ? 2 : 1)} % de las veces, frente al ${es(100 * nv, pj < .01 ? 2 : 1)} % si fueran independientes.` })
    }
    p *= pj; est *= ej; const q = Math.min(Math.max(pj, 1e-6), 1 - 1e-6), l = Math.log(q / (1 - q)), sd = Math.max(...ls.map(sdOf))
    for (let i = 0; i < 4000; i++) noise[i] *= 1 / (1 + Math.exp(-(l + sd * gauss(r))))
  }
  noise.sort()
  const missing = xs.filter(x => x.odds == null).map(x => x.label), same = by.size < xs.length, total = missing.length || same ? null : rd(xs.reduce((a, x) => a * x.odds, 1), 2)
  const g = new Map<string, Set<number>>(), notes: string[] = []
  for (const x of xs) { const k = x.match.comp.name + '|' + x.market_name; g.set(k, (g.get(k) || new Set()).add(x.match.id)) }
  for (const [k, ids] of g) if (ids.size >= 3) { const [c, m] = k.split('|'); notes.push(`${ids.size} selecciones del mismo tipo (${m.toLowerCase()}) en ${c}: si el modelo se equivoca con esa liga, fallan juntas.`) }
  est = total ?? rd(est, 2)
  return { est, est_real: xs.every(x => x.est_book), est_books: [...new Set(xs.map(x => x.est_book).filter(Boolean))].sort(), ev_est: rd(p * est - 1), legs: xs, prob: rd(p, 6), range: [rd(noise[400], 6), rd(noise[3599], 6)], naive: rd(xs.reduce((a, x) => a * x.prob, 1), 6), odds: total, fair: p > 1e-6 ? rd(1 / p, 2) : null, implied: total ? rd(1 / total) : null,
    ev: total ? rd(xs.reduce((a, x) => a * (1 + x.ev), 1) - 1) : null, ev_raw: total ? rd(p * total - 1) : null, risk: p >= .45 ? 'Moderado' : p >= .2 ? 'Alto' : p >= .05 ? 'Muy alto' : 'Extremo', correlations: cors, notes,
    odds_note: same ? 'Con varias selecciones del mismo partido, la casa fija su propia cuota: no es el producto de las individuales.' : missing.length ? `Falta la cuota de: ${missing.join(', ')}.` : null }
}

// ------------------------------------------------------------------ combinadas
const MODES: any = { conservadora: { name: 'Conservadora', legs: [2, 3], p: [.62, .93], odds: [1.7, 3.2], conf: 50 }, equilibrada: { name: 'Equilibrada', legs: [3, 6], p: [.42, .9], odds: [4, 9], conf: 50 }, alta: { name: 'Cuota alta', legs: [4, 9], p: [.28, .9], odds: [15, 45], conf: 45 }, muyalta: { name: 'Cuota muy alta', legs: [6, 12], p: [.28, .9], odds: [50, 300], conf: 45 } }
export function search(xs: any[], lo: number, hi: number, nMin: number, nMax: number, k = 3, width = 900) {
  const by = new Map<number, any[]>(); for (const x of xs) by.set(x.match.id, [...(by.get(x.match.id) || []), x])
  type B = [number, number, any[]]; let beams: B[] = [[0, 0, []]]
  for (const o of by.values()) {
    let bp = -1; const fr = [...o].sort((a, b) => b.odds - a.odds).filter(x => x.prob > bp && ((bp = x.prob), true))
    const next: B[] = [...beams]
    for (const [l, lp, ch] of beams) if (ch.length < nMax) for (const x of fr) { const t = l + Math.log(x.odds); if (t <= Math.log(hi) + 1e-9) next.push([t, lp + Math.log(x.prob), [...ch, x]]) }
    const cells = new Map<string, B[]>(); for (const b of next) { const c = b[2].length + '|' + Math.round(b[0] / .08); const v = cells.get(c); if (v) v.push(b); else cells.set(c, [b]) }
    beams = [...cells.values()].flatMap(v => v.sort((a, b) => b[1] - a[1]).slice(0, 4))
    if (beams.length > width) beams = beams.sort((a, b) => b[0] + b[1] - a[0] - a[1]).slice(0, width)
  }
  const v = (b: B) => b[0] + 1.15 * b[1] + .1 * b[2].length, ok = beams.filter(b => b[2].length >= nMin && b[2].length <= nMax && b[0] >= Math.log(lo) - 1e-9).sort((a, b) => v(b) - v(a))
  const res: { ids: Set<string>, xs: any[] }[] = []
  for (const b of ok) {
    const ids = new Set<string>(b[2].map(x => `${x.match.id}|${x.market}|${x.sel}`)), lim = Math.max(Math.floor(ids.size / 2), 1)
    if (res.every(r => [...ids].filter(i => r.ids.has(i)).length <= lim)) res.push({ ids, xs: b[2] })
    if (res.length === k) break
  }
  return res.map(r => r.xs)
}
const OTHER = 'Las casas españolas aún no han publicado cuotas suficientes para esto. Se usan también las de casas de fuera, como DraftKings: en la tuya pueden ser distintas.'
async function combos(s: any, list: any[], b: any) {
  const { rows, analyzed, matches, pf } = await rowsFor(s, list), custom = b.mode === 'personalizada'; let cfg: any, xs: any[]
  if (custom) { const mk = b.markets?.length ? b.markets : pf.markets, t = Math.max(+b.target || 5, 1.2); const n = Math.min(Math.max(b.max_legs || pf.legs, 2), 12); cfg = { name: 'Personalizada', legs: [Math.max(2, Math.min(n - 1, new Set(rows.filter(x => x.odds).map(x => x.match.id)).size)), n], p: [.05, .97], odds: [t * .9, t * 1.2], conf: 0 }; xs = rows.filter(x => mk.includes(x.market)) }
  else { cfg = { ...MODES[b.mode] }; if (b.mode === 'conservadora') cfg.legs = [2, Math.min(3, Math.max(2, pf.legs))]; xs = rows.filter(x => allowed(x, pf)) }
  const fit = (l: any[]) => l.filter(x => x.odds && x.prob >= cfg.p[0] && x.prob <= cfg.p[1] && x.confidence.score >= cfg.conf && (custom || x.ev > -.08)), all = xs
  xs = fit(all); let note: string | null = null
  const go = () => search(xs, cfg.odds[0], cfg.odds[1], cfg.legs[0], cfg.legs[1]); let found = go()
  if (!found.length && custom && cfg.legs[0] > 2) { cfg.legs[0] = 2; found = go() }      // con tantas selecciones no sale esa cuota: se prueba con menos
  if (!found.length) {      // sin cuotas suficientes de casas españolas, se prueba con las que haya publicado cualquier otra
    const more = fit(all.map(x => x.odds || !x.est_book ? x : { ...x, odds: x.est, book: x.est_book, odds_at: x.est_at, odds_stale: false, ev: x.ev_est, ev_raw: rd(x.prob * x.est - 1) }))
    if (more.length > xs.length) { const old = xs; xs = more; found = go(); if (found.length) note = OTHER; else xs = old }
  }
  const n = new Set(xs.map(x => x.match.id)).size
  return { mode: b.mode, name: cfg.name, criteria: { legs: cfg.legs, odds: cfg.odds.map((x: number) => rd(x, 2)), min_prob: cfg.p[0] }, items: await Promise.all(found.map(f => describe(s, f))), matches, analyzed, candidates: xs.length, note,
    why_none: found.length ? null : n < cfg.legs[0] ? `Solo ${n} partido(s) tienen selecciones con cuota real que cumplen los criterios; hacen falta al menos ${cfg.legs[0]}.` : `No hay ninguna combinación con cuota total entre ${es(cfg.odds[0])} y ${es(cfg.odds[1])} que cumpla los criterios. Añade partidos, mercados o selecciones.` }
}
async function evaluate(s: any, legs: any[]) {
  if (!legs?.length || legs.length > 20 || new Set(legs.map(l => l.match_id + l.market)).size < legs.length) fail('Selecciones no válidas o repetidas en el mismo mercado.', 422)
  const list = [...new Set(legs.map(l => +l.match_id))].map(i => s.by.get(i)).filter(Boolean).map(view), { rows } = await rowsFor(s, list)
  for (const m of list) {
    const want = new Set<string>(legs.filter(l => +l.match_id === m.id && player(l.market)).map(l => l.market)); if (!want.size || m.status !== 'scheduled' || ms(m.kickoff) <= now()) continue
    const b = (await file(`m/${m.id}.json`))?.bl?.data; if (b) rows.push(...playerRows(b, m, want))
  }
  const xs = legs.map(l => rows.find(x => x.match.id === +l.match_id && x.market === l.market && x.sel === l.sel))
  if (xs.some(x => !x)) fail('Alguna selección ya no está disponible: el partido ha empezado o no tiene datos suficientes.')
  return describe(s, xs)
}

// ------------------------------------------------------------------ apuestas guardadas
export function settle(mk: string, sel: string, m: any) {
  if (m.status !== 'finished' || m.hg == null || m.ag == null || m.nosettle) return null
  const [hc, ac, hy, ay, hr, ar] = m.st || [], k = mk.slice(0, 2)
  if (['CO', 'HC', 'AC'].includes(k) && (hc == null || ac == null)) return null
  if (k === 'CA' && (hy == null || ay == null)) return null
  return hit(mk, sel, m.hg, m.ag, (hc ?? 0) + (ac ?? 0), hc ?? 0, (hy ?? 0) + (ay ?? 0) + (hr ?? 0) + (ar ?? 0))
}
/** Resultado de una selección de jugador con las estadísticas del partido. 'void' si no jugó o la fuente no lo publica. */
async function settlePlayer(s: any, l: any) {
  const q = player(l.market)!, late = now() - ms(l.kickoff) > 4 * 864e5, eid = l.espn ?? s.by.get(l.match_id)?.espn; if (!eid) return late ? 'void' : null
  try {
    const r = await fetch(`https://site.api.espn.com/apis/site/v2/sports/soccer/${s.meta.espn[l.comp]}/summary?event=${eid}`); if (!r.ok) return null
    const e = await r.json(), st = e.header?.competitions?.[0]?.status; if (st?.type?.state !== 'post') return null
    const ps = (e.rosters || []).flatMap((t: any) => t.roster || []), val = (p: any, k: string) => +(p.stats?.find((x: any) => x.abbreviation === k)?.value ?? 0)
    if ((st.period ?? 2) > 2 || ps.filter((p: any) => p.starter).length < 20 || !ps.some((p: any) => val(p, 'FC') + val(p, 'FA') + val(p, 'SHOT') > 0)) return late ? 'void' : null
    const p = ps.find((x: any) => +x.athlete.id === q.id); if (!p || !(p.starter || p.subbedIn)) return 'void'
    return value({ fc: val(p, 'FC'), fa: val(p, 'FA'), sh: val(p, 'SHOT'), sot: val(p, 'SOG'), g: val(p, 'G'), a: val(p, 'A'), yc: Math.min(val(p, 'YC') + val(p, 'RC'), 1) }, q.mk) > q.line
  } catch { return null }
}
async function legState(s: any, l: any) {
  const same = (h: string, a: string, c: string, t: string) => h === l.home && a === l.away && c === l.comp && Math.abs(ms(t) - ms(l.kickoff)) < 40 * 864e5
  let m = s.by.get(l.match_id); if (!m || !same(m.home.name, m.away.name, m.comp.code, m.kickoff)) m = s.items.find((x: any) => same(x.home.name, x.away.name, x.comp.code, x.kickoff))
  if (m) m = view(m)
  else if (ms(l.kickoff) < now() - 864e5) { const r = ((await file('resultados.json')) || []).find((x: any) => same(x[1], x[2], x[0], x[3])); if (r) m = { kickoff: r[3], status: r[4], hg: r[5], ag: r[6], st: r[7] } }
  if (!m) return null
  if (player(l.market) && m.status === 'finished') return settlePlayer(s, l)
  if (m.status === 'postponed' && now() - ms(m.kickoff) > 3 * 864e5) return 'void'
  return settle(l.market, l.sel, m)
}
function bankroll(s: any, bs: any[]) {
  const lim = prefs(s).limits
  return Object.fromEntries([['day', 1], ['week', 7], ['month', 30]].map(([k, d]: any) => { const sp = bs.filter(b => ms(b.created_at) > now() - d * 864e5).reduce((a, b) => a + (b.stake || 0), 0); return [k, { spent: rd(sp, 2), limit: lim[k] ?? null, left: lim[k] != null ? rd(Math.max(lim[k] - sp, 0), 2) : null }] }))
}
async function bets(s: any) {
  const all = get('apuestas', []); let dirty = false
  await refreshLive(s, all.filter((b: any) => !b.settled).flatMap((b: any) => b.legs.map((l: any) => s.by.get(l.match_id)).filter(Boolean)))
  for (const b of all) {
    if (b.settled) continue
    const st = await Promise.all(b.legs.map((l: any) => legState(s, l))); b.legs.forEach((l: any, i: number) => { if (l.state !== st[i]) { l.state = st[i]; dirty = true } })
    if (st.includes(false)) Object.assign(b, { settled: true, won: false, returned: 0 })
    else if (st.every(x => x === 'void')) Object.assign(b, { settled: true, won: null, returned: b.stake || 0 })
    else if (st.every(x => x === true || x === 'void')) { let p = b.price || 0; st.forEach((x, i) => { if (x === 'void') p = Math.max(p / (b.legs[i].odds || b.legs[i].est || 1 / b.legs[i].prob), 1) }); Object.assign(b, { settled: true, won: true, returned: rd((b.stake || 0) * p, 2) }) }
    dirty ||= !!b.settled
  }
  if (dirty) put('apuestas', all)
  const items = [...all].reverse().map((b: any) => ({ ...b, deletable: b.legs.every((l: any) => ms(l.kickoff) > now()) })), done = items.filter((b: any) => b.settled && b.won != null), sum = (f: any) => done.reduce((a: number, b: any) => a + f(b), 0)
  const st = sum((b: any) => b.stake || 0), rt = sum((b: any) => b.returned || 0), k = done.findIndex((b: any) => b.won)
  return { items, bankroll: bankroll(s, all), losing_streak: k < 0 ? done.length : k, summary: { n: done.length, won: done.filter((b: any) => b.won).length, staked: rd(st, 2), returned: rd(rt, 2), roi: st ? rd(rt / st - 1) : null, expected_hits: rd(sum((b: any) => b.prob), 2) } }
}
async function addBet(s: any, x: any) {
  const all = get('apuestas', []), stake = Math.max(+x.stake || 0, 0)
  for (const [k, n] of [['day', 'diario'], ['week', 'semanal'], ['month', 'mensual']]) { const b: any = bankroll(s, all)[k]; if (b.limit != null && b.spent + stake > b.limit + 1e-9) fail(`Esta apuesta supera tu límite ${n} de ${es(b.limit, 2)} € (llevas ${es(b.spent, 2)} €). No se ha guardado.`) }
  const r = await evaluate(s, x.legs), price = x.price || r.odds
  if (x.price != null && !(x.price > 1)) fail('La cuota debe ser mayor que 1.', 422)
  if (stake && !price) fail('Indica la cuota total que te ofrece la casa para registrar el importe.', 422)
  const id = Math.max(0, ...all.map((b: any) => b.id)) + 1
  put('apuestas', [...all, { id, kind: r.legs.length > 1 ? x.kind : 'simple', price, prob: r.prob, stake, created_at: new Date().toISOString(), settled: false, won: null, returned: null,
    legs: r.legs.map((l: any) => ({ match_id: l.match.id, market: l.market, sel: l.sel, label: l.label, odds: l.odds, est: l.est, prob: l.prob, home: l.match.home.name, away: l.match.away.name, kickoff: l.match.kickoff, comp: l.match.comp.code, espn: s.by.get(l.match.id)?.espn, state: null })) }])
  return { id }
}

// ------------------------------------------------------------------ fichas
async function match(s: any, id: number) {
  const a = await file(`m/${id}.json`), raw = s.by.get(id)
  if (!a) fail(raw ? `El análisis completo se publica para los partidos de los ${s.meta.deep[1]} días siguientes y los ${s.meta.deep[0]} anteriores.` : 'Este partido queda fuera del periodo publicado.', 404)
  if (raw) await refreshLive(s, [raw])
  const m = raw ? view(raw) : null, out = { ...a, absent: a.bl?.data?.absent, match: { ...a.match, ...(m && { kickoff: m.kickoff, status: m.status, minute: m.minute, hg: m.hg, ag: m.ag }) } }
  const open = out.match.status === 'scheduled' && ms(out.match.kickoff) > now(), d = open && raw ? await dayOf(raw) : null
  if (a.prediction && d) out.prediction = { ...a.prediction, markets: rowsOf(s, out.match, d, prefs(s).es_only) }
  else if (a.prediction) { out.prediction = null; out.why_none = 'El partido ya ha empezado o terminado: no se generan pronósticos nuevos.' }
  if (raw?.espn && ms(raw.kickoff) < now() + 3 * 36e5) try {
    const r = await fetch(`https://site.api.espn.com/apis/site/v2/sports/soccer/${s.meta.espn[raw.comp.code]}/summary?event=${raw.espn}`)
    if (r.ok) {
      const e = await r.json(), line: any = {}, stats: any = {}
      for (const t of e.rosters || []) { const ps = (t.roster || []).map((p: any) => ({ id: p.athlete.id, name: p.athlete.displayName, num: p.jersey, pos: p.position?.abbreviation, starter: !!p.starter })); if (ps.length) line[t.homeAway] = { formation: t.formation, players: ps } }
      for (const t of e.boxscore?.teams || []) if (t.statistics?.length) stats[t.homeAway] = Object.fromEntries(t.statistics.map((x: any) => [x.name, x.displayValue]))
      out.lineups = Object.keys(line).length ? line : null; out.live_stats = out.match.status !== 'scheduled' && Object.keys(stats).length ? stats : null; out.lineups_at = new Date().toISOString()
      if (out.lineups && out.prediction) out.prediction.markets.forEach((x: any) => { x.risks = x.risks.filter((t: string) => !t.startsWith('Alineaciones sin confirmar')) })
    }
  } catch { /* sin alineaciones */ }
  return out
}
async function builder(s: any, id: number) {
  const a = await match(s, id), b = a.bl || { data: null, why_none: a.why_none || 'Los datos de jugadores de este partido todavía no están publicados.' }
  const ok = b.data && a.prediction, f = ok ? await file(`m/${id}.json`) : null
  return { data: ok ? b.data : null, why_none: ok ? null : a.why_none || b.why_none, match: a.match, rows: ok ? a.prediction.markets : [], sim: f?.prediction.sim, lineups: a.lineups, meta: { phi: s.meta.phi, corr: s.meta.corr } }
}
async function odds(s: any, id: number) {
  const raw = s.by.get(id); if (!raw) fail('Ese partido queda fuera del periodo publicado.', 404)
  const c = (await file(`m/${id}.json`))?.cmp || { markets: {}, history: [], probs: null, ev_adj: s.meta.ev_adj }, mk: any = structuredClone(c.markets)
  for (const v of Object.values<any>(mk)) v.books = v.books.map((b: any) => ({ ...b, stale: now() - ms(b.at) > 864e5 })).filter((b: any) => now() - ms(b.at) < 96 * 36e5)
  const mine = manual(id)
  for (const o of mine) {
    const d = s.names[o.market]; mk[o.market] ??= { name: d.name, fair: null, books: [], sels: d.sels.map((x: any) => ({ code: x.code, label: x.label.replace('Local', raw.home.name).replace('Visitante', raw.away.name).replace('del local', 'de ' + raw.home.name).replace('del visitante', 'de ' + raw.away.name) })) }
    let b = mk[o.market].books.find((x: any) => x.book === o.book); if (!b) mk[o.market].books.push(b = { book: o.book, es: true, manual: true, at: o.at, stale: false, prices: {}, margin: null })
    b.prices[o.sel] = o.price; if (o.at < b.at) b.at = o.at; b.stale = now() - ms(b.at) > 864e5
    const cs = d.sels.map((x: any) => x.code); if (o.market !== 'DC' && cs.every((x: string) => b.prices[x])) b.margin = rd(cs.reduce((a: number, x: string) => a + 1 / b.prices[x], 0) - 1)
  }
  for (const k of Object.keys(mk)) if (!mk[k].books.length) delete mk[k]
  return { ...c, match: view(raw), markets: mk, history: [...c.history, ...mine.map((o: any) => ({ book: o.book, market: o.market, sel: o.sel, price: o.price, at: o.at, source: 'manual' }))] }
}
const norm = (x: string) => x.normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase()
async function find(s: any, q: string) {
  q = norm(q.trim()); if (q.length < 2) return { teams: [], matches: [] }
  const teams = (await file('equipos.json')).filter((t: any) => norm(t.name).includes(q)).sort((a: any, b: any) => +!a.league - +!b.league || a.name.length - b.name.length).slice(0, 12), ids = new Set(teams.map((t: any) => t.id))
  return { teams, matches: s.items.map(view).filter((m: any) => (ids.has(m.home.id) || ids.has(m.away.id)) && ms(m.kickoff) > now() - 108e5 && m.status !== 'postponed').slice(0, 12) }
}
function notices(s: any) {
  const pf = prefs(s), ms_ = s.items.map(view).filter((m: any) => m.p && ms(m.kickoff) < now() + 864e5 && pf.comps.includes(m.comp.code) && (!pf.fav_comps.length || pf.fav_comps.includes(m.comp.code) || pf.fav_teams.includes(m.home.id) || pf.fav_teams.includes(m.away.id)))
  const d = new Date().toLocaleDateString('es-ES', { day: '2-digit', month: '2-digit', year: 'numeric' }), read = get('avisos', [])
  const items = pf.notify && ms_.length ? [{ id: d, text: `Análisis del ${d} listos: ${ms_.length} partidos en las próximas 24 horas.`, link: '/oportunidades', at: s.meta.generated_at, read: read.includes(d) }] : []
  return { items, d }
}

// ------------------------------------------------------------------ rutas
export async function handle(path: string, method: string, b: any): Promise<any> {
  const u = new URL(path, 'http://x'), p = u.pathname, q = (k: string) => u.searchParams.get(k) || '', [, a, c, sub] = p.split('/')
  const s = await S()
  const me = () => ({ id: 1, name: 'Este dispositivo', email: '', is_owner: false, settings: prefs(s), unread: notices(s).items.filter(x => !x.read).length })
  if (method === 'GET') switch (a) {
    case 'status': return { signup: { first: false, open: false, code: false }, ready: true, phase: 'al día', error: null }
    case 'me': return me()
    case 'catalog': return s.meta.catalog
    case 'matches': { await refreshLive(s, range(s, q('start'), q('end'), q('comps'), 31)); return { items: range(s, q('start'), q('end'), q('comps'), 31).sort((x: any, y: any) => ms(x.kickoff) - ms(y.kickoff)), sources: times(s) } }
    case 'search': return find(s, q('q'))
    case 'match': return match(s, +c)
    case 'builder': return builder(s, +c)
    case 'singles': return singles(s, range(s, q('start'), q('end'), q('comps'), 10))
    case 'ranking': return ranking(s, range(s, q('start'), q('end'), q('comps'), 10))
    case 'odds': return odds(s, +c)
    case 'standings': return (await file(`c/${c}.json`)) ?? fail('Competición desconocida.', 404)
    case 'team': { const t = (await file(`e/${c}.json`)) ?? fail('Ese equipo no tiene ficha publicada.', 404); return { ...t, next: t.next?.map((m: any) => s.by.has(m.id) ? view(s.by.get(m.id)) : m) } }
    case 'report': return file('evaluacion.json')
    case 'performance': return (await file('rendimiento.json'))[q('only') || 'todas']
    case 'predictions': { const n = +q('page') || 0, st = q('state'), xs = (await file('pronosticos.json')).filter((x: any) => (!q('market') || x.market === q('market')) && (!q('comp') || x.match.comp.code === q('comp')) && (!st || (st === 'pendientes' ? !x.settled : st === 'aciertos' ? x.won === true : x.won === false))); return { items: xs.slice(n * 50, n * 50 + 50), more: xs.length > n * 50 + 50 } }
    case 'bets': return bets(s)
    case 'notifications': { const { items, d } = notices(s); if (items.length) put('avisos', [...get('avisos', []).filter((x: string) => x !== d).slice(-20), d]); return { items } }
    case 'sources': return { items: s.meta.sources, phase: 'al día', busy: false, signup_open: false, times: times(s) }
  }
  if (p === '/settings') { if (!(b.min_odds >= 1.01 && b.max_odds <= 1000 && b.min_odds < b.max_odds)) fail('La cuota mínima debe ser menor que la máxima.', 422); if (Object.values<any>(b.limits).some(v => v != null && v < 0)) fail('Los límites no pueden ser negativos.', 422); put('ajustes', b); navigator.storage?.persist?.().catch(() => {}); return me() }
  if (p === '/combos') { const ids = new Set(b.ids || []); return combos(s, range(s, b.start, b.end, b.comps || '', 10).filter((m: any) => !ids.size || ids.has(m.id)), b) }
  if (p === '/combos/evaluate') return evaluate(s, b.legs)
  if (p === '/bets') return addBet(s, b)
  if (a === 'bets' && method === 'DELETE') { const all = get('apuestas', []), x = all.find((y: any) => y.id === +c); if (!x) fail('Esa apuesta no existe.', 404); if (x.legs.some((l: any) => ms(l.kickoff) <= now())) fail('Ya ha empezado un partido: el registro no se puede borrar.'); put('apuestas', all.filter((y: any) => y !== x)); return { ok: true } }
  if (p === '/odds') {
    const raw = s.by.get(+b.match_id), m = raw && view(raw); if (!m || m.status !== 'scheduled' || ms(m.kickoff) <= now()) fail('Solo se pueden añadir cuotas antes del inicio del partido.')
    if (!(b.price > 1 && b.price <= 1000)) fail('La cuota debe ser mayor que 1.', 422)
    const book = b.book.slice(0, 60).trim() + ' (manual)'
    put('cuotas', [...get('cuotas', []).filter((o: any) => ms(o.at) > now() - 30 * 864e5 && !(o.match_id === m.id && o.book === book && o.market === b.market && o.sel === b.sel)), { match_id: m.id, book, market: b.market, sel: b.sel, price: b.price, at: new Date().toISOString() }]); return { ok: true }
  }
  if (a === 'odds' && sub === 'manual') { put('cuotas', get('cuotas', []).filter((o: any) => o.match_id !== +c)); return { ok: true } }
  return fail('Esta función no existe en la versión sin servidor.', 404)
}
