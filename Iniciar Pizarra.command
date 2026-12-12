#!/bin/bash
# Doble clic para abrir Pizarra en el Mac y dejarla accesible desde el iPhone en la misma red Wi-Fi.
cd "$(dirname "$0")" || exit 1
PORT="${PORT:-8000}"
if ! .venv/bin/python -c "import fastapi, sklearn, argon2" 2>/dev/null; then
  echo "Preparando la instalación (solo la primera vez)…"
  if ! command -v python3 >/dev/null; then echo "Falta Python 3. Descárgalo de python.org y vuelve a abrir este archivo."; read -r; exit 1; fi
  rm -rf .venv && python3 -m venv .venv && .venv/bin/python -m pip install -q -U pip && .venv/bin/python -m pip install -q -r requirements.txt || { echo "La instalación ha fallado. Revisa la conexión."; read -r; exit 1; }
fi
if curl -s -m 2 "http://localhost:$PORT/api/status" | grep -q signup; then open "http://localhost:$PORT"; echo "Pizarra ya estaba abierta."; exit 0; fi
if lsof -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then echo "El puerto $PORT está ocupado por otro programa. Prueba: PORT=8010 \"./Iniciar Pizarra.command\""; read -r; exit 1; fi
echo
echo "  En este Mac:    http://localhost:$PORT"
echo "  En el iPhone:   http://$(scutil --get LocalHostName).local:$PORT   (misma red Wi-Fi)"
IP=$(ipconfig getifaddr en0 || ipconfig getifaddr en1); [ -n "$IP" ] && echo "  Si no abre:     http://$IP:$PORT"
echo
echo "  Deja esta ventana abierta. Para cerrar Pizarra, pulsa Control-C."
echo
(until curl -s -m 1 "http://localhost:$PORT/api/status" >/dev/null; do sleep 0.5; done; open "http://localhost:$PORT") &
cd backend && exec caffeinate -i ../.venv/bin/python -m uvicorn futbol.main:app --host 0.0.0.0 --port "$PORT" --log-level warning
