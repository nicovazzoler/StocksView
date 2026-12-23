from types import SimpleNamespace

from app.api import scan
from app.models import Method, Step, Trigger, Zone

OK = ("ok", "Sí.")


def method(*statuses, side="long", zone=None):
    """Un método con estos estados; los que faltan para llegar a 5 quedan sin mirar."""
    steps = [
        Step(number=i + 1, name=f"Paso {i + 1}", status=s, detail=f"detalle {i + 1}")
        for i, s in enumerate([*statuses, *["skipped"] * (5 - len(statuses))])
    ]
    setup = SimpleNamespace(zone=zone) if zone else None
    return Method.model_construct(side=side, steps=steps, setup=setup, plan=None)


def test_clasifica_segun_hasta_donde_llega():
    assert scan.classify(method(*["ok"] * 5), 10)["stage"] == "opportunity"
    assert scan.classify(method("ok", "ok", "ok", "ok", "no"), 10)["stage"] == "no_reward"
    assert scan.classify(method("ok", "ok", "ok", "wait"), 10)["stage"] == "trigger"
    assert scan.classify(method("ok", "no"), 10)["stage"] == "none"
    # La C terminó fuera de la zona: no es "esperando la zona".
    assert scan.classify(method("ok", "ok", "no"), 10)["stage"] == "none"


def test_esperando_la_zona_dice_cuanto_falta():
    zone = Zone(low=95, high=98, label="Fin de la 2", start=0)

    out = scan.classify(method("ok", "ok", "wait", zone=zone), 100)

    assert out["stage"] == "zone" and out["zone_away_pct"] == 2.0
    assert out["detail"] == "detalle 3" and out["passed"] == 2


def test_una_vuelta_ordena_y_un_simbolo_roto_no_la_frena(service, monkeypatch):
    for symbol in ("AAA", "BBB", "CCC"):
        service.cache.add_symbol(symbol, 0)
    results = {
        "AAA": method("ok", "no"),
        "BBB": method(*["ok"] * 5),
    }

    def fake_mtf(_service, symbol, wait, **_kw):
        assert wait  # el escáner pide a Yahoo lo que esté viejo
        if symbol == "CCC":
            raise RuntimeError("Yahoo se cayó")
        return SimpleNamespace(
            method=results[symbol], trigger=Trigger(high=None, low=None, close=10)
        )

    monkeypatch.setattr(scan, "mtf", fake_mtf)
    pauses = []
    scanner = scan.Scanner(service, pause=2, clock=lambda: 1000, sleep=pauses.append)

    scanner.run_once()

    state = scanner.state()
    assert [(i.symbol, i.stage) for i in state.items] == [
        ("BBB", "opportunity"),
        ("AAA", "none"),
        ("CCC", "none"),
    ]
    assert state.items[2].error == "Yahoo se cayó"
    assert (state.done, state.total, state.running, state.finished_at) == (3, 3, False, 1000)
    assert pauses == [2, 2]  # entre símbolos, no después del último


def test_los_que_salen_del_selector_dejan_de_mostrarse(service, monkeypatch):
    service.cache.add_symbol("AAA", 0)
    monkeypatch.setattr(
        scan, "mtf", lambda *_a, **_k: SimpleNamespace(method=method("no"), trigger=None)
    )
    scanner = scan.Scanner(service, sleep=lambda _s: None)
    scanner.run_once()
    service.cache.remove_symbol("AAA")
    service.cache.add_symbol("BBB", 0)

    scanner.run_once()

    assert [i.symbol for i in scanner.state().items] == ["BBB"]


def test_anota_solo_los_cambios_de_etapa_y_los_recuerda_al_reiniciar(service, monkeypatch):
    from app.data.journal import Journal

    journal = Journal(service.cache.path)
    service.cache.add_symbol("AAA", 0)
    stages = iter([method("ok", "ok", "wait"), method("ok", "ok", "wait"), method(*["ok"] * 5)])
    monkeypatch.setattr(
        scan, "mtf", lambda *_a, **_k: SimpleNamespace(method=next(stages), trigger=None)
    )
    scanner = scan.Scanner(service, journal, sleep=lambda _s: None, clock=lambda: 7)

    scanner.run_once()
    scanner.run_once()  # sigue esperando la zona: no se anota
    # Reinicio: arranca desde lo anotado y no repite "none → zone".
    scan.Scanner(service, journal, sleep=lambda _s: None, clock=lambda: 8).run_once()

    events = [(e.symbol, e.from_stage, e.to_stage) for e in journal.events()]
    assert events == [("AAA", "zone", "opportunity"), ("AAA", "none", "zone")]
