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
| `GET /api/candles?symbol=AAPL&tf=1h` | Velas del caché. Si están viejas, las devuelve igual con `refreshing: true` y pide a Yahoo por detrás; solo espera a Yahoo si no hay nada guardado. `refresh=true` fuerza el pedido y lo espera |
| `GET /api/candles/refreshing?symbol=AAPL` | Si Yahoo sigue trayendo velas del símbolo por detrás. La página lo consulta cada 2 s y recién al terminar vuelve a bajar el gráfico |
| `GET /api/analysis?symbol=AAPL&tf=1D&atr_mult=2` | Pivotes del zigzag y los 3 mejores conteos de Elliott sobre las mismas velas. De 4h para abajo, solo los que encajan en la onda mayor; en 5m, el último máximo y mínimo menor. `atr_len` (14) y `atr_mult` (2) se pueden cambiar |
| `GET /api/analysis/mtf?symbol=AAPL&atr_mult=2` | Conteos de 1W a 15m encadenados, el gatillo de 5m, el semáforo del método de 5 pasos y el resumen |
| `GET/PUT/DELETE /api/overrides?symbol=AAPL&tf=1D` | Cambios a mano de esa acción y temporalidad: pivotes movidos, conteo elegido y zonas. `DELETE` vuelve al automático |
| `GET /api/zones` | Porcentajes de zona que usa el motor si no se cambian |
| `GET /api/symbols` | Los símbolos agrupados: "Mis símbolos" y una entrada por lista |
| `POST /api/symbols` | Agrega uno a "Mis símbolos": `{"symbol": "MSFT"}` |
| `DELETE /api/symbols/{symbol}` | Lo quita de "Mis símbolos" (las velas quedan en la base) |
| `GET /api/search?q=bitcoin` | Busca en Yahoo: acciones, ETF, índices y cripto |
| `GET /api/scan` | Lo último del escáner: en qué etapa está cada símbolo |
| `POST /api/scan` | Adelanta la próxima vuelta del escáner |
| `GET /api/scan/events` | Los cambios de etapa, del más nuevo al más viejo |
| `GET /api/positions` | Diario: posiciones abiertas y cerradas, y los límites del día |
| `POST /api/positions` | Abre una posición (una por símbolo) |
| `PATCH /api/positions/{id}` | Mueve el stop (solo a favor), el objetivo o la nota |
| `POST /api/positions/{id}/close` | Cierra con el precio de salida |
| `GET /api/lists` | Las listas que se pueden armar y cuáles ya están |
| `POST /api/lists/{id}` | Arma o vuelve a armar una lista con lo que dice Yahoo hoy (tarda unos segundos) |
| `DELETE /api/lists/{id}` | Quita la lista |

Temporalidades: `1W`, `1D`, `4h`, `1h`, `15m`, `5m`. Las de 4h se arman con las de 1h,
ancladas a la apertura de la rueda. Yahoo guarda 60 días de 5m y 15m y dos años de 1h:
lo que ya bajamos queda en la base aunque Yahoo lo borre.

## Zigzag

Marca un pivote cuando el precio se da vuelta más de `atr_mult` veces el ATR (14 velas,
suavizado de Wilder). Usa el máximo y el mínimo de cada vela. El último tramo se dibuja
punteado porque su pivote todavía puede moverse. El motor está en `backend/app/engine/`
y no depende de la API ni de los datos: recibe velas y devuelve pivotes.

En 1W y 1D el zigzag se agranda solo (×1,5, ×2, ×3… sobre el `atr_mult` pedido) hasta que
los pivotes que mira el conteo cubren el grado de la temporalidad: en 1W, el ciclo, toda la
historia en 20 pivotes; en 1D, el primario, un año y medio como mínimo en 12 pivotes. La
leyenda muestra el multiplicador usado. 1W se dibuja en escala logarítmica y, al abrir una
temporalidad, la vista se abre hasta el inicio del conteo.

1W además se cuenta en escala logarítmica (sobre ln(precio)): reglas, puntaje y zonas se
miden en porcentaje. En ciclos de décadas, una 1 de 2 a 7 y una 5 de 14 a 361 no se pueden
comparar en puntos; en porcentaje, sí. Las zonas de 1W dicen "(en escala log)".

## Conteos

Sobre los últimos pivotes del zigzag (12; 20 en 1W), el motor prueba toda combinación (contigua o no)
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

## De arriba hacia abajo

1W y 1D se cuentan solos. 4h se cuenta adentro de la onda en curso del mejor conteo de 1D,
1h adentro de la de 4h y 15m adentro de la de 1h:

- El conteo chico arranca en el pivote donde empezó la onda mayor (con 3 velas de margen).
- Tiene la forma que esa onda pide: en una 3, una 5 o una C, un impulso a favor; en una 2,
  una 4, una B o después de una 5, un ABC en contra; después de una C, un impulso que retoma.
- No pasa los límites de la onda mayor: el punto de arranque y, en una 4, el final de la 1.

Si nada encaja, la temporalidad dice "no encaja" y las de abajo quedan sin onda mayor. Si la
onda mayor recién empieza y abajo todavía no hay pivotes, dice "recién empieza". En 5m no se
cuentan ondas: se marcan el último máximo y mínimo menor, que son el gatillo del paso 4.

## Método de 5 pasos

El panel muestra un semáforo con los pasos del plan de trading, en orden: el primero que no
da verde corta (rojo = no, amarillo = todavía no).

1. **Tendencia (1D):** un impulso alcista habilita largos y uno bajista, cortos. Un ABC
   corrige la tendencia de fondo, que va para el otro lado. Terminada la 5, no se opera.
2. **Dónde estoy (15m):** baja de 1D a 15m buscando el final de una corrección en contra. En
   plena 3 o 5 de 15m, "llegué tarde". Si algo no encaja, corta acá.
3. **Zona de Fibonacci:** el precio tiene que estar en la zona de la corrección de mayor grado
   que encontró el paso 2 (o, si la C ya terminó, la C tiene que medir 100–161,8% de la A).
4. **Gatillo (5m):** romper el último máximo menor (largos) o mínimo menor (cortos).
5. **Riesgo:** el objetivo tiene que pagar al menos 2 veces el riesgo y la posición no puede
   pasar capital × palanca (7.000 × 3 = 21.000 USD). El tamaño sale de arriesgar el 1% del
   capital (70 USD): acciones = 70 ÷ distancia de la entrada al stop.

Con los 5 en verde, el resumen dice **Oportunidad de compra** (o de venta) y el gráfico marca
entrada, stop y objetivo. El plan aparece desde el paso 3, con "entrada si rompe" el gatillo.

| Setup (según la corrección del paso 2) | Stop | Objetivo |
|---|---|---|
| Final de la 2 (onda 3) | inicio de la 1 | 161,8% de la 1 desde el final de la 2; la mitad sale en 100%. Al pasar el final de la 1, stop a la entrada |
| Final de la 4 (onda 5) | final de la 2 | la 5 igual a la 1 desde el final de la 4 (el plan no fija este objetivo) |
| Final de una corrección (C o tramo en contra) | extremo de la corrección | volver al extremo anterior de la tendencia |

En cortos, todo espejado. Capital, riesgo, palanca y relación mínima están en
`TradingRules` (`backend/app/config.py`).

Todavía no reconoce la ruptura de un triángulo (llega con los patrones extra de la fase 7).

## Listas

El selector de símbolos agrupa por lista. Las listas se arman solas con el screener de Yahoo,
ordenado por market cap, y se vuelven a armar con **Listas → Actualizar** cuando cambia el
ranking:

- **Por país:** el índice principal, su ETF y las 10 acciones más grandes. Salen solas
  EE. UU., Brasil, Argentina y Japón; desde el botón **Listas** se agregan Alemania, Francia,
  España, Italia, Países Bajos, Corea del Sur, Hong Kong, Taiwán e India.
- **Top 50 mundial:** las más grandes del mundo pasadas a dólares, con el ticker de EE. UU.
  si la empresa tiene uno (TSM y no 2330.TW).
- **Cripto:** lista fija (BTC, ETH, SOL, XRP, BNB, DOGE, ADA contra el dólar), sin
  screener. Las cripto operan las 24 horas todos los días: se piden a Yahoo también el fin de
  semana y las velas de 4h cortan en 0, 4, 8… UTC. El tamaño del paso 5 va en unidades, con
  fracciones.

Cómo se eligen:

- **Solo las del país.** En cada bolsa cotizan también extranjeras (BDRs en Brasil, Apple en
  Xetra). Se descartan las que reportan en otra moneda y, en la zona euro, las que tienen
  sede en otro país.
- **Argentina por ADR.** Se opera por ADR, así que el universo son las argentinas que
  cotizan en EE. UU., ordenadas por market cap.
- **Una por empresa.** Dos clases de la misma empresa (PETR3/PETR4, GOOG/GOOGL) quedan una
  sola vez: la de más volumen.

Límites conocidos:

- Las locales grandes que reportan en dólares no entran: TotalEnergies en Francia.
- No hay listas de México, Canadá, Reino Unido, Suiza, Australia ni Chile. Ahí la mayoría
  de lo que lista el screener son extranjeras que reportan en dólares, igual que varias
  locales grandes, y no hay un dato barato que las separe bien.

Las listas por defecto se arman en segundo plano la primera vez que arranca la app. Si Yahoo
falla, se agregan desde el panel. "Mis símbolos" son los que agregás a mano; los de las
listas se sacan quitando la lista.

**Buscador.** El cuadro del toolbar busca por ticker o por nombre ("bitcoin", "petrobras"):
primero en tus listas y después en Yahoo. Lo que ya está se abre; lo nuevo se suma a "Mis
símbolos". Enter sin resultado marcado agrega el ticker tal cual. Los pares de
exchange que Yahoo no tiene se traducen solos: BTCUSDT, BTC-USDT o BTC/USDT abren BTC-USD (el
USDT vale un dólar, el gráfico es el mismo). **Quitar** saca el símbolo
abierto de "Mis símbolos".

## Oportunidades

Un escáner corre el método de 5 pasos sobre todos los símbolos del selector (Mis símbolos y
las listas), uno por vez, con una pausa entre cada uno para no saturar a Yahoo. Cada vuelta
pide a Yahoo lo que esté viejo, así que también deja las velas al día. Arranca con el
servidor y vuelve a empezar 15 minutos después de terminar (`STOCKSVIEW_SCAN_MINUTES`,
`STOCKSVIEW_SCAN_PAUSE` en segundos); con ~90 símbolos, una vuelta tarda unos 3 minutos.

El botón **Oportunidades** los agrupa por qué tan avanzado está el setup, con filtro de
compra o venta:

- **Oportunidad:** los 5 pasos en verde, con entrada, stop y objetivo. El número en el botón
  cuenta estas.
- **Esperando el gatillo:** en la zona, falta romper el máximo o mínimo menor de 5m.
- **Esperando la zona:** al final de una corrección, con cuánto le falta en %.
- **No paga el riesgo:** todo en verde, pero el objetivo no da 2 veces el riesgo o la
  posición pasa 21.000 USD.

Usa el zigzag de 2×ATR y los conteos a mano guardados. Click en uno lo abre.

La pestaña **Cambios** anota cada vez que un símbolo pasa de una etapa a otra (por ejemplo
de esperando la zona a esperando el gatillo), con la hora y el precio. Se guarda en la base,
así que sobrevive a los reinicios. Si se tilda, el navegador avisa con una notificación
cuando aparece una oportunidad (con la pestaña del visor abierta).

## Posiciones

El plan del panel tiene **Abrí esta posición**: carga entrada, stop, objetivo y tamaño en el
diario, y se pueden corregir con lo que de verdad se hizo (el tamaño se recalcula al 1%).
En **Posiciones**:

- Las abiertas, con el resultado ahora en R y en USD (con el último precio de 5m guardado).
  Se dibujan en el gráfico como "Mi entrada", "Mi stop" y "Mi objetivo".
- **Stop a la entrada**: se resalta cuando el precio pasó el final de la 1. El stop solo se
  mueve a favor.
- **Cerrar** con el precio de salida. El resultado en R se mide siempre con el stop de la
  entrada.
- Los límites del día del plan: operaciones de hoy (máx. 3), pérdidas seguidas (2 cortan el
  día) y riesgo abierto entre todas (máx. 5% del capital). "Hoy" es en la hora de Buenos
  Aires (`timezone` en `backend/app/config.py`).

El paso 5 del método usa el diario: da "no" si ya hay una posición en ese símbolo, si se
tocó un límite del día o si el riesgo abierto pasaría el tope.

## MCP (para usar desde Claude)

El servidor también es un servidor MCP en `/mcp` (Streamable HTTP). Claude Code, Claude
Desktop u otro cliente MCP pueden usar el escáner, el método y el diario con los mismos datos
que la página.

| Herramienta | Qué hace |
|---|---|
| `oportunidades` | Lo último del escáner, con filtro de compra o venta |
| `cambios` | Los cambios de etapa, de todos o de un símbolo |
| `analizar` | El método de 5 pasos y el plan de un símbolo |
| `posiciones` | El diario y los límites del día |
| `abrir_posicion` | Anota una posición; lo que no se pasa sale del plan actual |
| `mover_stop` | Mueve el stop (solo a favor) o lo lleva a la entrada |
| `cerrar_posicion` | Cierra con el precio de salida |

Las que escriben solo anotan en el diario: no operan en ningún broker.

Para sumarlo a Claude Code (con usuario y contraseña configurados, va en el header):

```bash
claude mcp add --transport http stocksview https://tu-dominio/mcp \
  --header "Authorization: Basic $(printf 'usuario:contraseña' | base64)"
```

Pide el mismo usuario y contraseña que la página. Un pedido que llega desde una página web
(con `Origin`) se rechaza: los clientes MCP no mandan ese header.

## Resumen

Arriba del semáforo, un recuadro junta todo en castellano (armado con reglas, sin IA):

- **La cadena:** qué conteo manda en cada temporalidad, de 1W a 15m, y en qué onda de la
  mayor está.
- **Distancias:** cuánto le falta al precio para llegar a la zona de la corrección que mide
  el paso 3, y a qué % están las invalidaciones de las dos temporalidades más chicas.
- **Qué falta:** lo que tendría que pasar para que el semáforo avance (que termine una onda,
  que el precio llegue a la zona, que 5m rompa tal nivel).
- **Otras lecturas:** si en una temporalidad el segundo conteo puntúa casi igual que el
  primero (menos de 0,05 de diferencia), lo avisa.

## Edición a mano

En el panel, la sección **A mano** corrige lo que el motor ve distinto que uno. Se guarda en
la base por acción y temporalidad, y todo se recalcula (también las temporalidades de abajo y
el semáforo):

- **Mover pivote:** tocás el pivote y después la vela nueva; toma el máximo o el mínimo de
  esa vela. No puede pasar a sus vecinos. Tocar la vela original deshace el movimiento.
- **Marcar conteo:** elegís impulso o ABC y tocás los pivotes en orden, del inicio en
  adelante (con 2 o más puntos ya se puede guardar: 4 puntos de un impulso es "en la 4"). Sale
  primero en la lista con la marca "a mano", y si rompe una regla se muestra igual, avisando
  cuál. Las temporalidades de abajo se encuadran en ese conteo.
- **Zonas de Fibonacci:** los porcentajes de cada zona. Cambian la zona dibujada y la guía
  con la que se puntúan los conteos de esa temporalidad.
- **Volver al automático** borra los cambios de esa temporalidad.

Los pivotes movidos se guardan por la vela del zigzag: si cambiás el ATR × y ese pivote ya no
existe, el panel avisa que el cambio no se aplica.

## Job diario

Refresca todos los símbolos (los tuyos y los de todas las listas) en todas las
temporalidades, con una pausa entre símbolos para que Yahoo no corte por exceso de pedidos.
Programalo después del último cierre (22:00 UTC cubre Tokio, B3 y EE. UU.), en Coolify como
Scheduled Task sobre el mismo contenedor:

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
- Para pedir usuario y contraseña: `STOCKSVIEW_AUTH_USER` y `STOCKSVIEW_AUTH_PASSWORD`. Sin
  las dos, la app queda abierta. El chequeo de salud no la pide.
- Si Docker Hub limita las descargas, poné el build arg
  `BASE_IMAGE=public.ecr.aws/docker/library/python:3.13-slim`.

## Chequeos (los mismos que corre el CI en cada PR)

```bash
uv run ruff check
uv run ruff format --check
uv run pytest
```
