import { useState } from 'react'
import { api } from '../lib'
import { Btn, Field, Input, Note } from '../ui'
import { Mark } from '../App'

export default function Auth({ onDone, status }: any) {
  const su = status.signup; const [reg, setReg] = useState(su.first); const [f, set] = useState({ email: '', password: '', name: '', code: '' }); const [err, setErr] = useState(''); const [busy, setBusy] = useState(false)
  const go = async (e: any) => { e.preventDefault(); setBusy(true); setErr(''); try { onDone(await api(reg ? '/auth/register' : '/auth/login', 'POST', f)) } catch (x: any) { setErr(x.message) } setBusy(false) }
  const on = (k: string) => (e: any) => set({ ...f, [k]: e.target.value })
  return <main className="min-h-dvh grid md:grid-cols-2">
    <div className="hidden md:block bg-turf relative overflow-hidden" aria-hidden><svg viewBox="0 0 400 600" preserveAspectRatio="xMidYMid slice" className="absolute inset-0 w-full h-full" fill="none" stroke="var(--color-pitch)" strokeWidth="2.5">
      <rect x="30" y="30" width="340" height="540" /><path d="M30 300h340M110 30v90h180V30M155 30v36h90V30M110 570v-90h180v90M155 570v-36h90v36" /><circle cx="200" cy="300" r="52" />
      <g stroke="var(--color-away)" strokeWidth="4" strokeLinecap="round"><path d="m108 408 22 22m0-22-22 22M268 372l22 22m0-22-22 22M186 470l22 22m0-22-22 22" /><circle cx="150" cy="210" r="13" /><circle cx="262" cy="180" r="13" /><path d="M132 400C150 340 190 330 215 262S250 130 208 84" strokeDasharray="2 12" /><path d="m198 98 10-14 13 11" /></g></svg></div>
    <form onSubmit={go} className="self-center w-full max-w-sm mx-auto p-6 space-y-4">
      <div className="flex items-center gap-3 mb-6"><Mark s={40} /><span className="wide text-2xl font-bold tracking-tight">Pizarra</span></div>
      <div><h1>{reg ? 'Crea tu cuenta' : 'Entra en tu cuenta'}</h1><p className="text-mute mt-2">{reg && su.first ? 'Será la cuenta principal de esta instalación. Se guarda solo en tu servidor.' : 'Análisis estadístico de los partidos de cada jornada.'}</p></div>
      {reg && <Field label="Nombre"><Input autoComplete="name" value={f.name} onChange={on('name')} /></Field>}
      <Field label="Correo electrónico"><Input type="email" required autoComplete="email" value={f.email} onChange={on('email')} /></Field>
      <Field label="Contraseña" hint={reg ? 'Al menos 10 caracteres.' : undefined}><Input type="password" required minLength={reg ? 10 : 1} autoComplete={reg ? 'new-password' : 'current-password'} value={f.password} onChange={on('password')} /></Field>
      {reg && su.code && <Field label="Código de registro"><Input required value={f.code} onChange={on('code')} /></Field>}
      {err && <Note kind="warn">{err}</Note>}
      <Btn kind="main" type="submit" disabled={busy} className="w-full">{reg ? 'Crear cuenta' : 'Entrar'}</Btn>
      {!su.first && su.open && <Btn kind="ghost" className="w-full" onClick={() => setReg(!reg)}>{reg ? 'Ya tengo cuenta' : 'Crear una cuenta'}</Btn>}
      <p className="text-[13px] text-mute">Solo para mayores de 18 años.</p>
    </form>
  </main>
}
