# Pizarra

Centro de análisis estadístico de fútbol: pronósticos con probabilidades, apuestas simples, combinadas, comparador de cuotas y seguimiento de resultados. Una sola aplicación web que se instala en el iPhone y en el ordenador.

Pizarra analiza y registra. **No realiza apuestas, no garantiza beneficios y no ha demostrado superar a las casas** (ver «Qué esperar del modelo»).

## Abrirla en el Mac

Doble clic en `Iniciar Pizarra.command`. La primera vez instala lo necesario. Se abre el navegador y pide crear la cuenta principal.

Si macOS lo bloquea: Ajustes del Sistema > Privacidad y seguridad > Abrir igualmente. Si pregunta por conexiones entrantes, pulsa Permitir (hace falta para el iPhone).

Para tenerla en el Dock: en Safari, Archivo > Añadir al Dock. En Chrome, menú > Instalar.

## Abrirla en el iPhone

1. Con Pizarra abierta en el Mac y ambos en la misma Wi-Fi, escribe en **Safari** la dirección que muestra la ventana (`http://nombre-del-mac.local:8000`).
2. Compartir > Añadir a pantalla de inicio.

El Mac debe estar encendido con Pizarra abierta. La conexión local no va cifrada: úsala solo en tu Wi-Fi de confianza.

### Gratis y sin el Mac (GitHub)

`.github/workflows/pizarra.yml` actualiza los datos cada 3 horas en los servidores de GitHub, calcula los pronósticos y publica la aplicación en GitHub Pages. Es gratis en repositorios públicos.

1. Sube esta carpeta a un repositorio público. `data/` y `.env` no se suben.
2. En Settings > Pages, elige «GitHub Actions» como origen.
3. En Actions > Actualizar Pizarra, pulsa «Run workflow». La primera vez tarda alrededor de media hora.
4. Abre `https://tu-usuario.github.io/nombre-del-repositorio/` en Safari > Compartir > Añadir a pantalla de inicio.

Tus apuestas, cuotas manuales y ajustes se guardan solo en cada dispositivo (Configuración > Tus datos permite hacer una copia). El directo lo consulta el propio dispositivo. Los pronósticos quedan en `registro/pronosticos.csv`, con la fecha de cada uno en el historial de Git. Las cuotas de DraftKings llegan con el calendario de ESPN, sin clave. Las claves opcionales se guardan en Settings > Secrets and variables > Actions, como `ODDS_API_KEY` y `API_FOOTBALL_KEY`.

### Otras formas de usarla fuera de casa

- **Sin servidor:** instala Tailscale en el Mac y el iPhone. Crea una red privada cifrada entre ambos.
- **En Railway** (siempre disponible, sin el Mac, con HTTPS incluido):
  1. Crea una cuenta en railway.com con el plan Hobby.
  2. Sube esta carpeta como servicio. Usa el `Dockerfile` y `railway.json` incluidos.
  3. Añade un volumen montado en `/data`. Sin él, la cuenta y el historial se pierden en cada actualización.
  4. Define la variable `SIGNUP_CODE` con un código largo. Sin ella no se pueden crear cuentas.
  5. Genera el dominio público, ábrelo en Safari, crea la cuenta con el código y añádela a la pantalla de inicio.

  Pizarra ocupa unos 500 MB de memoria. Pon un límite de gasto en Railway.
- **En un servidor propio con Docker:** copia `.env.example` a `.env`, rellena `DB_PASSWORD` y `SIGNUP_CODE` y ejecuta `docker compose up -d --build`. Usa PostgreSQL. Pon delante un proxy con HTTPS.

La primera carga en un servidor nuevo tarda unos 15 minutos. El servidor empieza con su propia base: la cuenta y el historial del Mac no se copian.

## De dónde salen los datos

| Dato | Fuente | Clave |
|---|---|---|
| Resultados, tiros, córneres, tarjetas y xG (xG solo desde 2026-27) | football-data.co.uk | No |
| Cuotas 1X2 y 2,5 goles de 6 operadores | football-data.co.uk, dos veces por semana | No |
| Calendario, directo, escudos, clasificación, posesión, minutos de gol, alineaciones oficiales | ESPN, interfaz pública **no oficial**: puede cambiar sin aviso | No |
| Cuotas de Bet365 (partido y goleadores) y DraftKings (jugadores, córneres, goles por equipo) | ESPN, interfaz no oficial, cada 3 horas | No |
| Más operadores y cuotas más frecuentes | The Odds API | Sí, plan gratuito |
| Lesiones, sanciones y cuotas de más mercados | API-Football | Sí, plan gratuito limitado |

**Crear apuesta** (`/crear`) combina selecciones de un solo partido: faltas cometidas y recibidas, tiros, tiros a puerta, goles, asistencias y tarjetas de cada jugador, más los mercados del partido. Usa las estadísticas individuales de ESPN desde enero de 2026 (`sources/players.py`), reparte el total previsto de cada equipo entre sus jugadores (`engine/players.py`) y simula 40.000 partidos para la probabilidad conjunta (`engine/builder.py` y `frontend/src/sim.ts`). La primera descarga son unos 7.000 partidos. Las probabilidades suponen que el jugador es titular.

Las propuestas van de 3 a 12 selecciones, en cuatro niveles de cuota, y se puede fijar el número. En Apuestas simples, cada partido muestra su mejor selección y hasta 14 opciones más del mismo nivel de riesgo, seis de ellas de jugadores.

**Cuota aproximada.** Ninguna casa publica su precio de «crear apuesta». Pizarra parte de la cuota real de cada selección (`sources/prices.py`), las multiplica y descuenta la relación entre ellas. Si falta alguna, usa el margen habitual y lo marca con «≈». No es la cuota de tu casa. «Compensa desde» es otra cosa: la cuota mínima que haría falta según la probabilidad estimada.

Medido con unas 60.000 selecciones de titulares y sus cuotas de apertura en DraftKings (agosto-diciembre de 2026): apostar a todas habría perdido entre un 22 % y un 54 % según el mercado. Las probabilidades de jugador combinan el modelo con ese precio, porque donde discrepan mucho suele acertar más la casa.

Una cuota de hace más de 24 horas no se usa si hoy otra casa paga claramente menos.

Las claves se añaden en Configuración. Cada dato muestra fuente y fecha; si falta, se indica. Las cuotas con más de 24 horas se marcan como posiblemente desfasadas, y a los 4 días dejan de usarse. Comprueba siempre la cuota en la casa.

## Cómo se calcula

1. **Poisson** con ataque y defensa de cada equipo, ponderado por antigüedad. Aprende de goles y xG (o de tiros cuando no hay xG). Corrección de Dixon-Coles. Un único ajuste para todas las ligas, conectadas por las copas europeas.
2. **Elo** con regresión logística.
3. **Gradient boosting** con forma, descanso y carga de partidos.
4. **Mercado** sin margen (método de potencia).
5. Una **regresión logística** pondera los cuatro. El resultado ajusta una matriz de marcadores de la que salen todos los mercados de goles, así que siempre son coherentes entre sí.
6. Córneres y tarjetas: modelos propios con binomial negativa.

**Combinadas:** las selecciones del mismo partido se cuentan en una simulación conjunta de 40.000 marcadores, no se multiplican. Entre partidos distintos se multiplican y se da un intervalo por error de modelo.

**Valor esperado:** se corrige con el rendimiento real de cuotas pasadas, porque elegir las estimaciones más altas las infla.

## Qué esperar del modelo

Probado con 15.847 partidos, prediciendo cada semana solo con datos anteriores:

| | Error 1X2 | Error 2,5 goles | Acierto 1X2 |
|---|---|---|---|
| Frecuencia media | 1,0745 | 0,6927 | 43,6 % |
| Modelo propio, sin cuotas | 1,0108 | 0,6826 | 49,8 % |
| Mercado sin margen | 0,9967 | 0,6772 | 50,9 % |
| Estimación final | 0,9968 | 0,6773 | 51,0 % |

Las probabilidades están bien calibradas, pero igualan al mercado, no lo mejoran. Apostar a todas las señales de valor con Bet365 y bwin habría dado −1,6 % (±2,7). Los datos actualizados están en Historial > Evaluación del modelo.

## Mantenimiento

Con la aplicación abierta: directo cada minuto, datos cada 3 horas, reentrenamiento semanal. Los pronósticos se registran solos en las 36 horas previas y la base de datos impide modificarlos.

- Todo lo tuyo está en `data/`. Copia esa carpeta, con Pizarra cerrada, para tener un respaldo.
- Contraseña olvidada: `cd backend && ../.venv/bin/python -m futbol.admin tu@correo.com`
- Pruebas: `cd backend && ../.venv/bin/python -m pytest tests` (requiere `pip install pytest`)
- Interfaz: `cd frontend && npm ci && npm run build` (Node 22 o posterior)

## Estructura

- `backend/futbol/sources`: proveedores de datos
- `backend/futbol/engine`: motor estadístico independiente
- `backend/futbol/publish.py` y `frontend/src/local.ts`: versión sin servidor
- `backend/futbol/main.py`, `auth.py`, `jobs.py`, `track.py`: API, cuentas, actualización y seguimiento
- `frontend/src`: React y Tailwind

## Juego responsable

Solo mayores de 18 años. Puedes fijar límites de gasto en Configuración. Ayuda gratuita en España: 900 200 225 (FEJAR) y jugarbien.es.
