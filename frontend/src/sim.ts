// Simulación conjunta de un partido (marcador, córneres, tarjetas y jugadores) y comprobación de selecciones.
export const NSIM = 40000
export function rng(seed: number) { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296 } }
export const gauss = (r: () => number) => Math.sqrt(-2 * Math.log(1 - r())) * Math.cos(2 * Math.PI * r())
export function cdf(x: number) {   // error absoluto < 1,2e-7
  const z = Math.abs(x) / Math.SQRT2, t = 1 / (1 + z / 2)
  const r = t * Math.exp(-z * z - 1.26551223 + t * (1.00002368 + t * (.37409196 + t * (.09678418 + t * (-.18628806 + t * (.27886807 + t * (-1.13520398 + t * (1.48851587 + t * (-.82215223 + t * .17087277)))))))))
  return x >= 0 ? 1 - r / 2 : r / 2
}
export function ppf(p: number): number {
  const a = [-39.69683028665376, 220.9460984245205, -275.9285104469687, 138.357751867269, -30.66479806614716, 2.506628277459239], b = [-54.47609879822406, 161.5858368580409, -155.6989798598866, 66.80131188771972, -13.28068155288572]
  const c = [-.007784894002430293, -.3223964580411365, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783], d = [.007784695709041462, .3224671290700398, 2.445134137142996, 3.754408661907416]
  if (p > .97575) return -ppf(1 - p)
  if (p < .02425) { const q = Math.sqrt(-2 * Math.log(p)); return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1) }
  const q = p - .5, r = q * q
  return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)
}
export function countCdf(mu: number, phi: number) {
  const p = [phi <= 1.01 ? Math.exp(-mu) : Math.pow(1 / phi, mu / (phi - 1))]
  for (let k = 1; k < 41; k++) p.push(p[k - 1] * (phi <= 1.01 ? mu / k : (k - 1 + mu / (phi - 1)) / k * (1 - 1 / phi)))
  const t = p.reduce((a, b) => a + b, 0); let c = 0
  return p.map(v => (c += v / t))
}
const sims = new Map<string, any>()
export function simulate(id: number, sim: any, meta: any) {
  const key = id + '|' + sim.mch + '|' + sim.mk + '|' + sim.M[0]; if (sims.has(key)) return sims.get(key)
  const N = 11, r = rng(id * 7919 + 17), cum: number[] = [], pt = new Array(21).fill(0); let c = 0
  sim.M.forEach((v: number, i: number) => { cum.push(c += v); pt[Math.floor(i / N) + i % N] += v })
  const ct = [0]; for (const v of pt) ct.push(ct[ct.length - 1] + v)
  const mk = [['co', sim.mch + sim.mca, 'corners'], ['ca', sim.mk, 'cards']].map(([k, mu, n]: any) => ({ k, rho: meta.corr[n], cdf: countCdf(mu, meta.phi[n]) }))
  const ph = sim.mch / (sim.mch + sim.mca), g: any = { hg: new Int8Array(NSIM), ag: new Int8Array(NSIM), co: new Int8Array(NSIM), ca: new Int8Array(NSIM), hc: new Int8Array(NSIM) }
  for (let i = 0; i < NSIM; i++) {
    const u = r() * c; let lo = 0, hi = 120; while (lo < hi) { const m = (lo + hi) >> 1; if (cum[m] > u) hi = m; else lo = m + 1 }
    const h = Math.floor(lo / N), a = lo % N, z = ppf(Math.min(Math.max(ct[h + a] + r() * pt[h + a], 1e-6), 1 - 1e-6)); g.hg[i] = h; g.ag[i] = a
    for (const q of mk) { const w = cdf(q.rho * z + Math.sqrt(1 - q.rho ** 2) * gauss(r)); let k = 0; while (k < 40 && q.cdf[k] < w) k++; g[q.k][i] = k }
    let b = 0; for (let k = 0; k < g.co[i]; k++) if (r() < ph) b++; g.hc[i] = b
  }
  if (sims.size > 12) sims.clear(); sims.set(key, g); return g
}
export function hit(mk: string, sel: string, h: number, a: number, co: number, hc: number, ca: number) {
  if (mk === '1X2') return sel === '1' ? h > a : sel === 'X' ? h === a : h < a
  if (mk === 'DC') return sel === '1X' ? h >= a : sel === '12' ? h !== a : h <= a
  if (mk === 'BTTS') return (h > 0 && a > 0) === (sel === 'yes')
  const v = ({ OU: h + a, HG: h, AG: a, CO: co, HC: hc, AC: co - hc, CA: ca } as any)[mk.slice(0, 2)], l = +mk.slice(2)
  return sel === 'over' ? v > l : v < l
}

// ------------------------------------------------------------------ jugadores
const ST = ['fc', 'fa', 'sh', 'sot', 'g', 'a', 'yc']
export const SRC: any = { FC: 'fc', FR: 'fa', TI: 'sh', TP: 'sot', GO: 'g', AS: 'a', TA: 'yc' }
export function player(market: string) { const m = /^J(\d+)\.([A-Z]{2})(\d\.5)$/.exec(market); return m ? { id: +m[1], mk: m[2], line: +m[3] } : null }
export const value = (d: any, mk: string) => mk === 'GA' ? d.g + d.a : d[SRC[mk]]

/** Estadísticas simuladas de los jugadores elegidos, ligadas a los goles y tarjetas de cada partido simulado. */
export function samplePlayers(g: any, b: any, ids: number[], mk0: number, seed: number) {
  const r = rng(seed * 31 + 5), out = new Map<number, any>(), [c0, c1] = b.card
  for (const [side, key] of [['home', 'hg'], ['away', 'ag']]) {
    const ps = b.players.filter((p: any) => p.side === side && ids.includes(p.id)); if (!ps.length) continue
    const lam = b.tot[side][4], norm = (v: number[], mx: number) => { const s = v.reduce((a, x) => a + x, 0); return v.map(x => x / Math.max(s / mx, 1)) }
    const sh = norm(ps.map((p: any) => p.mu[4] / lam), .97), as = norm(ps.map((p: any) => p.mu[5] / lam), .9).map((x, i) => x / (1 - sh[i])), n = g[key]
    const G = ps.map(() => new Int8Array(NSIM)), A = ps.map(() => new Int8Array(NSIM))
    const pick = (c: number[]) => { let u = r(); for (let i = 0; i < c.length; i++) if ((u -= c[i]) < 0) return i; return -1 }
    for (let i = 0; i < NSIM; i++) for (let k = 0; k < n[i]; k++) { const w = pick(sh), v = pick(as); if (w >= 0) G[w][i]++; if (v >= 0 && v !== w) A[v][i]++ }
    ps.forEach((p: any, j: number) => {
      const mu: any = Object.fromEntries(ST.map((k, i) => [k, p.mu[i]])), d: any = { g: G[j], a: A[j] }
      const nb = (m: number, f: number) => { const c = countCdf(Math.max(m, 1e-4), f); return () => { const u = r(); let k = 0; while (k < 40 && c[k] < u) k++; return k } }
      const x1 = nb(mu.sot - mu.g, b.phi.sot), x2 = nb(mu.sh - mu.sot, b.phi.sh), x3 = nb(mu.fc, b.phi.fc), x4 = nb(mu.fa, b.phi.fa)
      for (const k of ['sot', 'sh', 'fc', 'fa', 'yc']) d[k] = new Int8Array(NSIM)
      for (let i = 0; i < NSIM; i++) {
        d.sot[i] = d.g[i] + x1(); d.sh[i] = d.sot[i] + x2(); d.fc[i] = x3(); d.fa[i] = x4()
        d.yc[i] = r() < 1 - Math.exp(-mu.yc * g.ca[i] / mk0 * (c0 + c1 * d.fc[i]) / (c0 + c1 * mu.fc)) ? 1 : 0
      }
      out.set(p.id, d)
    })
  }
  return out
}
export function maskOf(market: string, sel: string, g: any, pl: Map<number, any> | null, n = NSIM) {
  const m = new Uint8Array(n), q = player(market)
  if (!q) { for (let i = 0; i < n; i++) m[i] = hit(market, sel, g.hg[i], g.ag[i], g.co[i], g.hc[i], g.ca[i]) ? 1 : 0; return m }
  const d = pl!.get(q.id), a = q.mk === 'GA' ? d.g : d[SRC[q.mk]], b = q.mk === 'GA' ? d.a : null
  for (let i = 0; i < n; i++) m[i] = a[i] + (b ? b[i] : 0) > q.line ? 1 : 0
  return m
}

// ------------------------------------------------------------------ textos y filas
const NAMES: any = { FC: 'Faltas cometidas', FR: 'Faltas recibidas', TI: 'Tiros', TP: 'Tiros a puerta', GO: 'Marca', AS: 'Da una asistencia', GA: 'Marca o asiste', TA: 'Recibe tarjeta' }
const ONE: any = { GO: 'marca', AS: 'da una asistencia', GA: 'marca o asiste', TA: 'recibe tarjeta' }, MANY: any = { FC: 'faltas cometidas', FR: 'faltas recibidas', TI: 'tiros', TP: 'tiros a puerta' }
const WHAT: any = { ...MANY, GO: 'goles', AS: 'asistencias', GA: 'goles y asistencias', TA: 'tarjetas' }
export const p90 = (p: any, mk: string) => mk === 'GA' ? p.p90[4] + p.p90[5] : p.p90[ST.indexOf(SRC[mk])]
export function playerRows(b: any, match: any, only?: Set<string>) {
  const out: any[] = []
  for (const p of b.players) b.lines.forEach((code: string, j: number) => {
    const market = `J${p.id}.${code}`; if (only && !only.has(market)) return
    const mk = code.slice(0, 2), ln = +code.slice(2), sc = p.conf[j]
    out.push({ market, sel: 'over', prob: p.p[j], prob_model: p.p[j], range: [p.lo[j], p.hi[j]], fair: Math.round(100 / p.p[j]) / 100, est: p.px?.[j][0] ?? Math.round(100 / p.p[j]) / 100, est_book: p.px?.[j][1] ?? null, odds: null, book: null, odds_at: null, odds_stale: null, odds_age_h: null, odds_manual: null, implied: null, implied_fair: null, edge: null, edge_fair: null, ev: null, ev_raw: null,
      confidence: { score: sc, level: sc >= 78 ? 'Alta' : sc >= 50 ? 'Media' : 'Baja', data: Math.min(p.n / 15, 1) }, label: p.name + ': ' + (ONE[mk] || `${ln + .5} o más ${MANY[mk]}`), market_name: NAMES[mk], player: p.id, side: p.side, cat: mk, match,
      reasons: [`${p.name} (${match[p.side].name}): ${p90(p, mk).toFixed(2).replace('.', ',')} ${WHAT[mk]} por cada 90 minutos en ${p.n} partidos con datos desde enero de 2026.`, `Titular en ${p.starts} de los últimos ${p.of} partidos de su equipo.`], risks: ['El cálculo supone que sale de titular.'] })
  })
  return out
}

// ------------------------------------------------------------------ propuestas de un solo partido
// `price`: cuota aproximada que pagaría una casa por la combinada entera
export const MODES: any = {
  segura: { name: 'Más probable', legs: [2, 3], price: [1.5, 2.2], each: [1.1, 1.22] }, media: { name: 'Equilibrada', legs: [4, 6], price: [2.8, 5.5], each: [1.22, 1.36] },
  alta: { name: 'Cuota alta', legs: [6, 8], price: [7, 16], each: [1.36, 1.55] }, muyalta: { name: 'Cuota muy alta', legs: [8, 12], price: [18, 60], each: [1.55, 1.85] },
}
/** Cuota de varias selecciones del mismo partido: el producto, descontando lo relacionadas que están. Nunca menos que la mejor de ellas. */
export const samePrice = (es: number[], naive: number, joint: number) => { const f = es.reduce((a, b) => a * b, 1); return Math.min(Math.max(f * naive / Math.max(joint, 1e-6), ...es), f) }
const pop = (v: number) => { v -= (v >>> 1) & 0x55555555; v = (v & 0x33333333) + ((v >>> 2) & 0x33333333); return (((v + (v >>> 4)) & 0x0f0f0f0f) * 0x01010101) >>> 24 }
const W = 256, SUB = W * 32

/** Once con el que se buscan propuestas: el oficial si ya se conoce; si no, los que más han sido titulares. */
export function eleven(b: any, side: string, official?: Set<number> | null) {
  const ps = b.players.filter((p: any) => p.side === side)
  if (official?.size) return ps.filter((p: any) => official.has(p.id))
  const gk = ps.filter((p: any) => p.grp === 0).slice(0, 1); return [...gk, ...ps.filter((p: any) => p.grp !== 0).slice(0, 11 - gk.length)]
}
/** `count`: número exacto de selecciones; sin él, cada tipo usa el suyo. */
export function propose(rows: any[], g: any, pl: Map<number, any>, mode: string, count = 0, k = 4) {
  const cfg = MODES[mode], [least, N] = count ? [count, count] : cfg.legs, [lo, hi] = count ? cfg.each.map((v: number) => v ** count) : cfg.price
  const real = rows.some(x => x.player && x.est_book), goal = Math.log(Math.sqrt(lo * hi)) / N     // con cuotas de jugadores publicadas, solo se usan esas
  const xs = rows.filter(x => x.prob >= .1 && x.prob <= .95 && x.est >= 1.08 && x.est <= hi && x.confidence.score >= 40 && (!x.player || !real || x.est_book)).map((x, i) => {
    const m = maskOf(x.market, x.sel, g, pl, SUB), bits = new Int32Array(W); let n = 0; for (let i = 0; i < SUB; i++) if (m[i]) { bits[i >> 5] |= 1 << (i & 31); n++ }
    return { i, n, x, bits, fix: x.prob / Math.max(n / SUB, 1e-3), cat: x.cat || x.market.slice(0, 2), who: x.player ?? 'equipo' }
  })
  const players = xs.some(c => c.who !== 'equipo'), maxCat = Math.max(2, Math.ceil(N / 3)), maxTeam = players ? Math.floor(N / 3) + 1 : N, ease = Math.min(1, 4 / N)
  const both = (a: Int32Array, b: Int32Array) => { let n = 0; for (let w = 0; w < W; w++) n += pop(a[w] & b[w]); return n }
  // relación entre cada pareja: 0 si no pueden darse a la vez o si una ya incluye a la otra
  const rel = xs.map((a, i) => Float64Array.from(xs.slice(0, i), b => { const n = both(a.bits, b.bits); return !n || n > .97 * Math.min(a.n, b.n) ? 0 : n * SUB / (a.n * b.n) }))
  const link = (a: any, b: any) => a.i > b.i ? rel[a.i][b.i] : rel[b.i][a.i]
  type B = { ls: any[], bits: Int32Array, p: number, fix: number, v: number, q: number }
  let beam: B[] = [{ ls: [], bits: new Int32Array(W).fill(-1), p: 1, fix: 1, v: 0, q: 1 }]; const done: B[] = []
  const val = (b: B) => b.v + Math.log(b.p * b.q)      // lo que devuelve de media cada euro: así se eligen las selecciones mejor pagadas
  const path = (b: B) => val(b) - .5 * Math.abs(Math.log(b.q) - goal * b.ls.length)     // por el camino, cerca de la cuota que se busca
  for (let d = 0; d < N; d++) {
    const next: B[] = [], seen = new Set<string>()
    for (const b of beam) for (const c of xs) {
      if (b.ls.includes(c)) continue
      const sameWho = b.ls.filter(q => q.who === c.who).length, sameCat = b.ls.filter(q => q.cat === c.cat).length
      if (sameWho >= (c.who === 'equipo' ? maxTeam : 2) || sameCat >= (c.who === 'equipo' ? 2 : maxCat) || b.ls.some(q => q.who === c.who && q.cat === c.cat)) continue
      const id = [...b.ls, c].map(q => q.i).sort((a, z) => a - z).join(); if (seen.has(id)) continue; seen.add(id)
      if (b.ls.some(l => !link(l, c))) continue
      const n = both(b.bits, c.bits), few = n < 60, fix = b.fix * c.fix
      const p = Math.min(few ? b.ls.reduce((a, l) => a * link(l, c), b.p * c.x.prob) : n / SUB * fix, b.p, c.x.prob)      // con pocos casos simulados no se puede contar: se usa la relación por parejas
      if (p < .0005 || (d > 0 && (p > b.p * .97 || p > c.x.prob * .97))) continue       // casi imposible, o una ya incluye a la otra
      const ls = [...b.ls, c], q = samePrice(ls.map(l => l.x.est), ls.reduce((a, l) => a * l.x.prob, 1), p); if (q > hi) continue
      next.push({ ls, bits: null as any, p, fix, q, v: b.v + c.x.confidence.score / 400 + (c.who === 'equipo' ? 0 : .12) - ease * (.12 * sameCat + .2 * sameWho) })
    }
    if (d + 1 >= least) done.push(...next.filter(b => b.q >= lo).sort((a, b) => val(b) - val(a)).slice(0, 400))
    // se guardan caminos variados para que las propuestas no sean todas iguales
    const use = new Map<any, number>(); beam = next.sort((a, b) => path(b) - path(a)).filter(b => { const l = b.ls[b.ls.length - 1], n = use.get(l) || 0; use.set(l, n + 1); return n < 8 }).slice(0, 90)
    for (const b of beam) { b.bits = new Int32Array(W).fill(-1); for (const c of b.ls) for (let w = 0; w < W; w++) b.bits[w] &= c.bits[w] }
  }
  const res: B[] = [], end = (b: B) => val(b) + .2 * b.ls.length       // cada selección cuesta margen: se compensa para no quedarse siempre en el mínimo
  for (const b of done.sort((a, b) => end(b) - end(a))) { if (b.ls.every(l => res.filter(r => r.ls.includes(l)).length < (N > 5 ? 3 : 2)) && res.every(r => r.ls.filter(l => b.ls.some(q => q.who === l.who && q.cat === l.cat)).length <= Math.floor(b.ls.length / 2))) res.push(b); if (res.length === k) break }
  return res.map(b => b.ls.map(l => l.x).sort((a, z) => z.prob - a.prob))
}
