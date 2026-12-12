import { useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { dayRange, qs, useApi } from '../lib'
import { Btn, Chip, Comp, DayPick, Empty, Fresh, Head, Load, MatchRow, Panel } from '../ui'
import { useMe } from '../App'

export default function Matches() {
  const { cat, me } = useMe(); const [sp, setSp] = useSearchParams(); const d = +(sp.get('d') || 0); const nav = useNavigate()
  const [comp, setComp] = useState(''); const [sel, setSel] = useState<number[]>([]); const [picking, setPicking] = useState(false)
  const r = dayRange(d); const q = useApi('/matches' + qs({ start: r.start, end: r.end }), d === 0 ? 45000 : 0)
  const groups = useMemo(() => { const g: any = {}; (q.data?.items || []).forEach((m: any) => (g[m.comp.code] ||= []).push(m)); const o = [...me.settings.fav_comps, ...cat.comps.map((c: any) => c.code)]; return Object.entries(g).sort((a, b) => o.indexOf(a[0]) - o.indexOf(b[0])) as any[] }, [q.data])
  const shown = comp ? groups.filter(g => g[0] === comp) : groups
  const tg = (id: number) => setSel(s => s.includes(id) ? s.filter(x => x !== id) : [...s, id])
  const all = shown.flatMap(g => g[1]).filter((m: any) => m.p && m.status === 'scheduled').map((m: any) => m.id)
  return <>
    <Head title={d === 0 ? 'Partidos de hoy' : 'Calendario'} aside={<DayPick value={d} from={-30} to={40} onChange={(v: number) => { setSp(v ? { d: String(v) } : {}); setSel([]); setComp('') }} />}>Toca un partido para ver su análisis. Los resultados en directo se actualizan cada minuto.</Head>
    <Load q={q}>{(x: any) => <>
      {groups.length > 1 && <div className="scroll-x no-bar flex gap-2 mb-4 -mx-4 px-4 md:mx-0 md:px-0"><Chip on={!comp} onClick={() => setComp('')}>Todas ({x.items.length})</Chip>{groups.map(([c, ms]) => <Chip key={c} on={comp === c} onClick={() => setComp(c)}><Comp c={ms[0].comp} /> ({ms.length})</Chip>)}</div>}
      {all.length > 0 && <div className="flex flex-wrap items-center gap-2 mb-4"><Btn onClick={() => { setPicking(!picking); setSel([]) }}>{picking ? 'Cancelar selección' : 'Elegir partidos para una combinada'}</Btn>{picking && <><Btn kind="ghost" onClick={() => setSel(sel.length === all.length ? [] : all)}>{sel.length === all.length ? 'Quitar todos' : `Elegir los ${all.length}`}</Btn><Btn kind="main" disabled={sel.length < 2} onClick={() => nav('/combinadas', { state: { ids: sel, d } })}>Crear combinada ({sel.length})</Btn></>}</div>}
      {!shown.length && <Empty title="Sin partidos este día">Prueba otra fecha o añade competiciones en <Link to="/configuracion" className="underline">Configuración</Link>.</Empty>}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 items-start">{shown.map(([c, ms]) => <Panel key={c} className="!p-2"><h2 className="px-3 pt-2 pb-1 flex items-baseline gap-2"><Comp c={ms[0].comp} /><span className="text-sm text-mute font-normal">{ms[0].comp.country}</span></h2>{ms.map((m: any) => <MatchRow key={m.id} m={m} check={sel.includes(m.id)} onCheck={picking && m.status === 'scheduled' ? () => tg(m.id) : null} />)}</Panel>)}</div>
      <Fresh s={x.sources} /></>}</Load>
  </>
}
