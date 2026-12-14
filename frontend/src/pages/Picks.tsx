import { useState } from 'react'
import { dayRange, qs, useApi } from '../lib'
import { DayPick, Empty, EvNote, Fresh, Head, Load, Note, Pick, Seg } from '../ui'

export function Best() {
  const [d, setD] = useState(0); const r = dayRange(d); const q = useApi('/ranking' + qs({ start: r.start, end: r.end }))
  return <><Head title="Mejores oportunidades del día" aside={<DayPick value={d} onChange={setD} to={6} />}>La mejor de cada partido y más opciones debajo. Ordenadas por probabilidad, valor esperado, calidad de los datos, fiabilidad histórica y estabilidad.</Head>
    <Load q={q} text="Comparando los partidos">{(x: any) => <><EvNote a={x.ev_adj} />
      {!x.items.length ? <Empty title="Hoy no hay nada que destacar">{x.matches ? 'Ninguna selección con cuota real y datos suficientes cumple tus criterios. No apostar también es una buena decisión.' : 'No quedan partidos por empezar este día.'}</Empty> : <>
        <p className="text-soft mb-4">{x.analyzed} de {x.matches} partidos con datos suficientes. {x.positive ? `${x.positive} de las ${x.items.length} selecciones tienen valor esperado positivo tras la corrección, por un margen pequeño.` : 'Ninguna tiene valor esperado positivo tras la corrección: a estas cuotas, la ventaja es de la casa.'}</p>
        <ol className="grid grid-cols-1 xl:grid-cols-2 gap-4 items-start">{x.items.map((p: any, i: number) => <li key={p.match.id}><Pick x={p} rank={<>{i + 1}.º<span className="block text-[13px] text-mute font-normal mt-1" title={Object.entries(p.score_parts).map(([k, v]) => `${k}: ${v}`).join('\n')}>{String(p.score).replace('.', ',')} / 100</span></>} /></li>)}</ol></>}
      <Fresh s={x.sources} /></>}</Load></>
}

const INFO: any = { conservadora: 'Mercados con probabilidad estimada alta, entre el 62 % y el 93 %.', equilibrada: 'Probabilidad intermedia con cuota real publicada.', riesgo: 'Probabilidad por debajo del 42 %: fallan más veces de las que aciertan.', valor: 'Selecciones cuyo valor esperado sigue siendo positivo después de corregirlo con el histórico.' }
export function Singles() {
  const [d, setD] = useState(0); const [c, setC] = useState('conservadora'); const r = dayRange(d); const q = useApi('/singles' + qs({ start: r.start, end: r.end }))
  return <><Head title="Apuestas simples" aside={<DayPick value={d} onChange={setD} to={6} />}>La selección más interesante de cada partido según el nivel de riesgo y, debajo, más opciones del mismo partido.</Head>
    <Load q={q} text="Estudiando los mercados">{(x: any) => <>
      <div className="mb-3"><Seg label="Categoría" value={c} onChange={setC} items={Object.entries(x.names).map(([k, n]) => [k, `${n} (${x.categories[k].length})`])} /></div>
      <p className="text-soft mb-4">{INFO[c]}</p>{c === 'riesgo' && <Note kind="warn" className="mb-4">Aquí lo normal es perder la apuesta. Usa importes pequeños y dentro de tu límite.</Note>}{c !== 'conservadora' && <EvNote a={x.ev_adj} />}
      {!x.categories[c].length ? <Empty title="Nada en esta categoría">{c === 'valor' ? 'Ninguna cuota supera hoy la estimación del modelo con margen suficiente. Es lo habitual: las casas ajustan bien los precios.' : 'Prueba otro día o amplía los mercados y el rango de cuotas en Configuración.'}</Empty> :
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 items-start">{x.categories[c].map((p: any) => <Pick key={p.match.id + p.market + p.sel} x={p} />)}</div>}
      {x.skipped.length > 0 && <p className="text-sm text-mute mt-4">{x.skipped.length} partidos descartados por falta de datos.</p>}<Fresh s={x.sources} /></>}</Load></>
}
