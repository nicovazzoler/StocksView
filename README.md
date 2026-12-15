# StocksView

Visor de velas que cuenta ondas de Elliott para el plan de trading intradía.
El plan de construcción está en el Doc "Plan del visor de análisis técnico".

## Correrlo en tu PC

Hace falta [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run uvicorn --app-dir backend app.main:app --reload
```

Abrí http://localhost:8000. La API responde en http://localhost:8000/api/health.

## Chequeos (los mismos que corre el CI en cada PR)

```bash
uv run ruff check
uv run ruff format --check
uv run pytest
```
