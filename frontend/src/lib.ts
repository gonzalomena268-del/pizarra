import { useCallback, useEffect, useRef, useState } from 'react'

export class ApiError extends Error { status: number; constructor(m: string, s: number) { super(m); this.status = s } }

export const STATIC = !!import.meta.env.VITE_STATIC   // versión sin servidor (GitHub Pages)

export async function api(path: string, method = 'GET', body?: any): Promise<any> {
  if (STATIC) return (await import('./local')).handle(path, method, body)
  let r: Response
  try {
    r = await fetch('/api' + path, { method, headers: body ? { 'Content-Type': 'application/json' } : undefined, body: body ? JSON.stringify(body) : undefined })
  } catch { throw new ApiError('No hay conexión con el servidor. Comprueba que Pizarra está abierta en el ordenador.', 0) }
  const d = await r.json().catch(() => null)
  if (!r.ok) {
    if (r.status === 401 && !path.startsWith('/auth') && path !== '/me') window.dispatchEvent(new Event('logout'))
    const m = typeof d?.detail === 'string' ? d.detail : 'Revisa los datos introducidos.'
    throw new ApiError(m, r.status)
  }
  return d
}

const memo = new Map<string, any>()
export const clearMemo = () => memo.clear()

export function useApi(path: string | null, every = 0) {
  const [st, set] = useState<any>({ data: path ? memo.get(path) : null, error: null, loading: !!path })
  const cur = useRef(path)
  const load = useCallback(async () => {
    if (!path) return
    try {
      const d = await api(path); memo.set(path, d); if (memo.size > 60) memo.delete(memo.keys().next().value)
      if (cur.current === path) set({ data: d, error: null, loading: false })
    } catch (e: any) { if (cur.current === path) set((s: any) => ({ data: s.data, error: e, loading: false })) }
  }, [path])
  useEffect(() => {
    cur.current = path
    set({ data: path ? memo.get(path) ?? null : null, error: null, loading: !!path }); load()
    if (!every) return
    const t = setInterval(() => { if (!document.hidden) load() }, every)
    return () => clearInterval(t)
  }, [path, every, load])
  return { ...st, reload: load }
}

const es = (n: number, d: number) => n.toLocaleString('es-ES', { minimumFractionDigits: d, maximumFractionDigits: d })
export const num = (v: any, d = 2) => (v == null ? 'Sin dato' : es(v, d))
/** Porcentaje. Añade decimales antes que enseñar un 0 % o un 100 % que no lo son. */
export const pct = (v: any, d = 0) => {
  if (v == null) return 'Sin dato'
  let n = d; if (v > 0 && v < 1) while (n < 3 && (+(v * 100).toFixed(n) === 0 || +(v * 100).toFixed(n) === 100)) n++
  return es(v * 100, n) + '\u00a0%'
}
export const sgn = (v: any, d = 1) => (v == null ? 'Sin dato' : (v > 0 ? '+' : v < 0 ? '−' : '') + es(Math.abs(v * 100), d) + '\u00a0%')
export const eur = (v: any) => (v ?? 0).toLocaleString('es-ES', { style: 'currency', currency: 'EUR' })
export const time = (s: string) => new Date(s).toLocaleTimeString('es-ES', { hour: '2-digit', minute: '2-digit' })
export const dayShort = (s: any) => new Date(s).toLocaleDateString('es-ES', { weekday: 'short', day: 'numeric', month: 'short' })
export const dateShort = (s: any) => new Date(s).toLocaleDateString('es-ES', { day: 'numeric', month: 'short', year: '2-digit' })
export const stamp = (s: any) => (s ? new Date(s).toLocaleString('es-ES', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : 'sin fecha')
export const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

export function dayRange(offset: number, days = 1) {
  const a = new Date(); a.setHours(0, 0, 0, 0); a.setDate(a.getDate() + offset)
  const b = new Date(a); b.setDate(b.getDate() + days)
  return { start: a.toISOString(), end: b.toISOString(), date: a }
}
export const qs = (o: any) => '?' + new URLSearchParams(Object.entries(o).filter(([, v]) => v != null && v !== '') as any).toString()
export const dayName = (o: number) => (o === 0 ? 'Hoy' : o === 1 ? 'Mañana' : o === -1 ? 'Ayer' : cap(dayShort(dayRange(o).date)))
