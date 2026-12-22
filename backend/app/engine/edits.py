"""Cambios a mano sobre lo que calcula el motor: pivotes movidos, conteo elegido y zonas."""

from collections.abc import Mapping, Sequence

from app.config import WaveGuides
from app.models import Candle, ManualCount, Pivot, PivotMove, ZoneKey, ZoneRange

GUIDE_ZONES = ("wave2", "wave4", "wave5", "wave_b", "wave_c")
TUPLE_ZONES = ("wave3_zone", "correction_zone")


def apply_moves(
    candles: Sequence[Candle], pivots: Sequence[Pivot], moves: Sequence[PivotMove]
) -> tuple[list[Pivot], list[str]]:
    """Corre cada pivote a la vela pedida, con el máximo o el mínimo de esa vela.

    Un pivote solo puede moverse entre sus dos vecinos, así el zigzag sigue alternando.
    Los movimientos que no se pueden aplicar (otro zigzag, otra vela) vuelven como notas.
    """
    index_of = {c.time: i for i, c in enumerate(candles)}
    out = list(pivots)
    notes: list[str] = []
    for move in moves:
        k = next((i for i, p in enumerate(out) if p.time == move.from_time), None)
        target = index_of.get(move.to_time)
        if k is None or target is None:
            notes.append("Un pivote movido a mano no está en este zigzag: probá el ATR × de antes.")
            continue
        lower = out[k - 1].index if k > 0 else -1
        upper = out[k + 1].index if k + 1 < len(out) else len(candles)
        if not lower < target < upper:
            notes.append(
                "Un pivote movido a mano quedaría del otro lado de su vecino: no se aplica."
            )
            continue
        pivot, candle = out[k], candles[target]
        price = candle.high if pivot.kind == "high" else candle.low
        out[k] = pivot.model_copy(update={"time": candle.time, "index": target, "price": price})
    return out, notes


def manual_points(
    pivots: Sequence[Pivot], count: ManualCount, moves: Sequence[PivotMove]
) -> list[Pivot] | None:
    """Los pivotes del conteo a mano, o None si alguno ya no está en el zigzag.

    Si un punto se movió después de elegirlo, se lo busca en su vela nueva.
    """
    moved = {m.from_time: m.to_time for m in moves}
    by_time = {p.time: p for p in pivots}
    points = [by_time.get(moved.get(t, t)) for t in count.points]
    return None if any(p is None for p in points) else points


def guides_with(guides: WaveGuides, zones: Mapping[ZoneKey, ZoneRange]) -> WaveGuides:
    """Las guías con los porcentajes de zona cambiados a mano."""
    update: dict = {}
    for key, zone in zones.items():
        low, high = sorted((zone.low, zone.high))
        if key in TUPLE_ZONES:
            update[key] = (low, high)
        else:
            update[key] = getattr(guides, key).model_copy(update={"low": low, "high": high})
    return guides.model_copy(update=update)
