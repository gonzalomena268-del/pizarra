from __future__ import annotations

import time
import httpx

client = httpx.Client(timeout=30, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 (pizarra; personal use)"})


def get(url, tries=4, wait=2.0, **kw):
    """GET con reintentos espaciados. Devuelve la respuesta 200 o None si el recurso no existe."""
    err = None
    for i in range(tries):
        try:
            r = client.get(url, **kw)
            if r.status_code == 200:
                return r
            if r.status_code in (400, 401, 403, 404):
                if r.status_code in (400, 404):
                    return None
                raise PermissionError(f"{httpx.URL(url).host}: HTTP {r.status_code}")  # nunca incluir la URL: puede llevar la clave
            err = f"HTTP {r.status_code}"
        except PermissionError:
            raise
        except httpx.HTTPError as e:
            err = type(e).__name__
        time.sleep(wait * (i + 1))
    raise RuntimeError(f"{httpx.URL(url).host}: {err}")
