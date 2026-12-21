# StocksView

Visor de velas que cuenta ondas de Elliott para el plan de trading intradía.
El plan de construcción está en el Doc "Plan del visor de análisis técnico".

## Correrlo en tu PC

Hace falta [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run uvicorn app.main:app --reload
```

Abrí http://localhost:8000. Las velas salen de Yahoo Finance y quedan guardadas en
`data/stocksview.db` (SQLite). La primera vez arranca con AAPL, NU y EWZ.

## Probar Yahoo antes que nada

Script suelto que baja AAPL, NU y EWZ en diario, 1h y 5m y muestra cuántas velas
vinieron y con cuánto retraso. Conviene correrlo en el VPS para confirmar que Yahoo
no bloquea esa IP:

```bash
uv run scripts/probar_yahoo.py
```

## API

| Ruta | Qué hace |
|---|---|
| `GET /api/health` | Responde `{"status": "ok"}` |
| `GET /api/candles?symbol=AAPL&tf=1h` | Velas del caché; si están viejas, primero pide a Yahoo. `refresh=true` fuerza el pedido |
| `GET /api/analysis?symbol=AAPL&tf=1D&atr_mult=2` | Pivotes del zigzag y los 3 mejores conteos de Elliott sobre las mismas velas. `atr_len` (14) y `atr_mult` (2) se pueden cambiar |
| `GET /api/symbols` | Lista de símbolos |
| `POST /api/symbols` | Agrega uno: `{"symbol": "MSFT"}` |
| `DELETE /api/symbols/{symbol}` | Lo quita de la lista (las velas quedan en la base) |

Temporalidades: `1W`, `1D`, `4h`, `1h`, `15m`, `5m`. Las de 4h se arman con las de 1h,
ancladas a la apertura de la rueda. Yahoo guarda 60 días de 5m y 15m y dos años de 1h:
lo que ya bajamos queda en la base aunque Yahoo lo borre.

## Zigzag

Marca un pivote cuando el precio se da vuelta más de `atr_mult` veces el ATR (14 velas,
suavizado de Wilder). Usa el máximo y el mínimo de cada vela. El último tramo se dibuja
punteado porque su pivote todavía puede moverse. El motor está en `backend/app/engine/`
y no depende de la API ni de los datos: recibe velas y devuelve pivotes.

## Conteos

Sobre los últimos 12 pivotes del zigzag, el motor prueba toda combinación (contigua o no)
como impulso 1-2-3-4-5 o como ABC, alcista y bajista. Cada punto tiene que ser el extremo
de su tramo, así una onda puede tener adentro sus pivotes menores.

- **Reglas** (filtro duro): la 2 no pasa el inicio de la 1, la 3 no es la más corta (con la
  5 sin terminar se compara solo con la 1) y la 4 no entra en el rango de la 1. En el ABC,
  la B no pasa el inicio de la A y la C pasa el final de la A.
- **Conteos incompletos**: "terminó la 3, estamos en la 4". Lo que pasó después del último
  punto tiene que seguir encajando: si el precio ya superó el final de la 3, ese conteo no va.
- **Puntaje** de 0 a 1: qué tan cerca caen las proporciones de las guías (2 en 50–61,8% de
  la 1, 3 en 161,8% de la 1, 4 en 23,6–38,2% de la 3, 5 en 61,8–100% de la 1, alternancia,
  B en 38,2–78,6% de la A y C en 100–161,8% de la A). Se achica según cuántas guías se
  pudieron medir: un ABC perfecto llega a 0,71. No es una probabilidad. Los pesos están en
  `backend/app/config.py`.
- **Zona**: dónde se espera que termine la onda en curso, por Fibonacci.
- **Invalida**: el precio que, si se cruza, rompe una regla. Un conteo terminado no tiene.

En el visor, el panel de la derecha muestra los 3 mejores. Tocás uno y se dibujan sus
etiquetas, la zona sombreada y la línea de invalidación.

## Job diario

Refresca todos los símbolos en todas las temporalidades. Programalo después del cierre
(en Coolify, como Scheduled Task sobre el mismo contenedor):

```bash
uv run python -m app.jobs.daily
```

En el contenedor: `/app/.venv/bin/python -m app.jobs.daily`. Sale con código 1 si algún
pedido falló.

## Deploy en Coolify

Coolify arma la imagen con el `Dockerfile` de la raíz.

- Puerto 8000.
- Volumen persistente en `/data`: ahí vive la base.
- Variables opcionales con prefijo `STOCKSVIEW_` (ver `backend/app/config.py`).
- Si Docker Hub limita las descargas, poné el build arg
  `BASE_IMAGE=public.ecr.aws/docker/library/python:3.13-slim`.

## Chequeos (los mismos que corre el CI en cada PR)

```bash
uv run ruff check
uv run ruff format --check
uv run pytest
```
