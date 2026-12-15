from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
def health() -> dict[str, str]:
    """Responde si la app está viva. Lo usan Coolify y Uptime Kuma."""
    return {"status": "ok"}
