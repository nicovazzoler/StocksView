"""Escáner: corre el método de 5 pasos sobre todos los símbolos y dice cuáles tienen setup.

Va en un hilo aparte, un símbolo por vez y con una pausa entre cada uno para no saturar a
Yahoo. Al terminar una vuelta espera `interval` y arranca otra; POST /api/scan la adelanta.
"""

import logging
import threading
import time
from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app.api.analysis import mtf
from app.api.journal import current_limits
from app.api.lists import groups
from app.data.journal import Journal
from app.data.service import CandleService
from app.models import DayLimits, Method, ScanEvent, Stage, TradePlan

log = logging.getLogger(__name__)
router = APIRouter()


class ScanItem(BaseModel):
    symbol: str
    name: str | None = None
    side: Literal["long", "short"] | None = None
    stage: Stage = "none"
    # Cuántos pasos seguidos dan "sí" desde el 1.
    passed: int = 0
    # El paso donde cortó: qué falta.
    detail: str = ""
    price: float | None = None
    # Con el precio fuera de la zona del paso 3: cuánto le falta, en %.
    zone_away_pct: float | None = None
    plan: TradePlan | None = None
    updated_at: int = 0
    error: str | None = None


class ScanState(BaseModel):
    items: list[ScanItem]
    running: bool
    done: int
    total: int
    # Cuándo terminó la última vuelta completa (None: todavía no terminó ninguna).
    finished_at: int | None = None


def classify(method: Method, price: float | None) -> dict:
    """Etapa del setup según hasta qué paso llega el método."""
    passed = next((i for i, s in enumerate(method.steps) if s.status != "ok"), len(method.steps))
    cut = method.steps[passed] if passed < len(method.steps) else None
    stage: Stage = "none"
    if passed == 5:
        stage = "opportunity"
    elif passed == 4:
        stage = "no_reward"
    elif passed == 3:
        stage = "trigger"
    elif passed == 2 and cut and cut.status == "wait":
        stage = "zone"
    away = None
    zone = method.setup.zone if method.setup else None
    if stage == "zone" and zone and price:
        edge = zone.high if price > zone.high else zone.low
        away = round(abs(edge - price) / price * 100, 2)
    return {
        "side": method.side,
        "stage": stage,
        "passed": passed,
        "detail": cut.detail if cut else "",
        "zone_away_pct": away,
        "plan": method.plan if stage in ("opportunity", "trigger", "no_reward") else None,
    }


class Scanner:
    def __init__(
        self,
        service: CandleService,
        journal: Journal | None = None,
        interval: float = 15 * 60,
        pause: float = 1.0,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.service = service
        self.journal = journal
        # Última etapa de cada símbolo, para anotar solo los cambios (también entre reinicios).
        self.stages: dict[str, str] = journal.last_stages() if journal else {}
        self.interval = interval
        self.pause = pause
        self.clock = clock
        self.sleep = sleep
        self.items: dict[str, ScanItem] = {}
        self.running = False
        self.done = 0
        self.total = 0
        self.finished_at: int | None = None
        self._wake = threading.Event()
        self._lock = threading.Lock()

    def symbols(self) -> list[tuple[str, str | None]]:
        """Todos los símbolos del selector, sin repetir, con su nombre."""
        seen: dict[str, str | None] = {}
        for group in groups(self.service.cache):
            for item in group.items:
                if item.symbol not in seen or (item.name and not seen[item.symbol]):
                    seen[item.symbol] = item.name
        return list(seen.items())

    def scan_symbol(
        self, symbol: str, name: str | None, limits: DayLimits | None = None
    ) -> ScanItem:
        now = int(self.clock())
        try:
            result = mtf(self.service, symbol, wait=True, limits=limits)
        except Exception as exc:  # un símbolo roto no frena la vuelta
            log.warning("Escáner: %s falló: %s", symbol, exc)
            return ScanItem(symbol=symbol, name=name, updated_at=now, error=str(exc))
        if result is None:
            return ScanItem(symbol=symbol, name=name, updated_at=now, error="Sin velas")
        price = result.trigger.close if result.trigger else None
        return ScanItem(
            symbol=symbol, name=name, price=price, updated_at=now, **classify(result.method, price)
        )

    def run_once(self) -> None:
        targets = self.symbols()
        with self._lock:
            self.running, self.done, self.total = True, 0, len(targets)
            # Los que se sacaron del selector dejan de mostrarse.
            keep = {s for s, _ in targets}
            self.items = {s: i for s, i in self.items.items() if s in keep}
        limits = (
            current_limits(self.journal, self.service.cache, self.clock()) if self.journal else None
        )
        try:
            for i, (symbol, name) in enumerate(targets):
                item = self.scan_symbol(symbol, name, limits)
                self.note_change(item)
                with self._lock:
                    self.items[symbol] = item
                    self.done = i + 1
                if i + 1 < len(targets):
                    self.sleep(self.pause)
            self.finished_at = int(self.clock())
        finally:
            self.running = False

    def note_change(self, item: ScanItem) -> None:
        """Anota en el diario si el símbolo cambió de etapa. Un error no cuenta como cambio."""
        before = self.stages.get(item.symbol, "none")
        if item.error or item.stage == before:
            return
        self.stages[item.symbol] = item.stage
        if self.journal:
            self.journal.add_event(
                ScanEvent(
                    time=item.updated_at,
                    symbol=item.symbol,
                    side=item.side,
                    from_stage=before,
                    to_stage=item.stage,
                    detail=item.detail,
                    price=item.price,
                )
            )

    def loop(self) -> None:
        while True:
            try:
                self.run_once()
            except Exception:
                log.exception("Escáner: la vuelta falló")
            self._wake.wait(self.interval)
            self._wake.clear()

    def start(self) -> None:
        threading.Thread(target=self.loop, daemon=True, name="scanner").start()

    def wake(self) -> None:
        """Adelanta la próxima vuelta. Si hay una en curso, no hace nada."""
        if not self.running:
            self._wake.set()

    def state(self) -> ScanState:
        order = {"opportunity": 0, "trigger": 1, "no_reward": 2, "zone": 3, "none": 4}
        with self._lock:
            items = sorted(
                self.items.values(),
                key=lambda i: (order[i.stage], i.zone_away_pct or 0, i.symbol),
            )
            return ScanState(
                items=items,
                running=self.running,
                done=self.done,
                total=self.total,
                finished_at=self.finished_at,
            )


@router.get("/scan")
def get_scan(request: Request) -> ScanState:
    return request.app.state.scanner.state()


@router.get("/scan/events")
def scan_events(request: Request, limit: int = 100) -> list[ScanEvent]:
    """Los cambios de etapa, del más nuevo al más viejo."""
    journal = request.app.state.journal
    return journal.events(min(max(limit, 1), 500))


@router.post("/scan")
def run_scan(request: Request) -> ScanState:
    request.app.state.scanner.wake()
    return request.app.state.scanner.state()
