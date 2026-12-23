"""Listas de símbolos armadas solas: por país (índice, ETF y las más grandes) y el top mundial.

Qué acciones entran sale del screener de Yahoo ordenado por market cap, así se mantiene al
día con solo volver a armar la lista. Una misma empresa cotiza en varias bolsas (ADRs, BDRs,
el SIC de México, Xetra...): se junta por nombre y se descartan las que no son de ese país.
"""

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol

from app.models import ListItem

# Bolsas de EE. UU. en el screener de Yahoo. Las OTC (PNK, OQB...) quedan afuera.
US_EXCHANGES = frozenset({"NMS", "NYQ", "NGM", "NCM", "ASE", "BTS", "PCX"})
OTC_EXCHANGES = frozenset({"PNK", "OQB", "OQX", "OBB", "OEM", "OGM"})
# Palabras que cambian entre el ADR y la acción local de la misma empresa.
_NOISE = "inc incorporated corp corporation co company ltd limited plc sa ag nv se spa sab de cv"
NAME_NOISE = frozenset(_NOISE.split() + ["class", "adr", "ads", "the", "a", "b", "c"])
# Acciones de B3: cuatro letras y 3 (ON), 4 a 6 (PN) u 11 (units). Del 31 al 39 son BDRs.
B3_LOCAL = re.compile(r"^[A-Z]{4}(3|4|5|6|11)\.SA$")
# Bonos que el screener marca como acción ("Crédit Agricole S.A. 1.4% BDS 20/07/2027").
NOT_STOCK = re.compile(r"\d%|\bBDS\b")


_AR = "MELI YPF GGAL BMA PAM VIST TGS CEPU BBAR SUPV LOMA TEO CRESY IRS EDN GLOB TX"
AR_ADRS = tuple(_AR.split())
# Bolsas que entran en el top mundial: región del screener → sufijo de su bolsa principal
# (None: las de EE. UU.). Las demás plazas de una región solo repiten empresas.
GLOBAL_MARKETS: dict[str, tuple[str, ...] | None] = {
    "us": None, "jp": (".T",), "kr": (".KS",), "tw": (".TW",), "hk": (".HK",),
    "cn": (".SS", ".SZ"), "in": (".NS",), "sa": (".SR",), "gb": (".L",), "fr": (".PA",),
    "de": (".DE",), "ch": (".SW",), "nl": (".AS",), "dk": (".CO",), "se": (".ST",),
    "es": (".MC",), "it": (".MI",), "ca": (".TO",), "au": (".AX",),
}  # fmt: skip
# Monedas que Yahoo da en centavos; el market cap igual viene en la moneda entera.
SUBUNITS = {"GBp": "GBP", "ZAc": "ZAR", "ILA": "ILS"}
PAGE = 250
MAX_PAGES = 4
MAX_CHECKED = 30  # Tope de consultas de sede por lista: cada una es un pedido a Yahoo.


@dataclass(frozen=True)
class ListSpec:
    id: str
    name: str
    index: tuple[str, str] | None = None  # (símbolo, nombre)
    etf: tuple[str, str] | None = None
    # Región del screener de Yahoo. Sin región y sin candidatos: el top mundial.
    region: str | None = None
    # Solo las que cotizan en la bolsa local (sufijo de Yahoo). Vacío: bolsas de EE. UU.
    suffixes: tuple[str, ...] = ()
    # Para descartar las extranjeras que cotizan ahí. `currency`: la moneda en que reporta,
    # sale gratis en el screener. `country`: la sede, cuesta un pedido por acción y se mira
    # solo en las que pasaron por moneda.
    currency: str | None = None
    country: str | None = None
    # Universo fijo, ordenado por market cap: para países que se operan por ADR.
    candidates: tuple[str, ...] = ()
    size: int = 10
    # Lista fija ((símbolo, nombre)), sin preguntar a Yahoo: las cripto no están en el screener.
    fixed: tuple[tuple[str, str], ...] = ()


def _country(id_, name, index, etf, region, suffix, currency=None, country=None) -> ListSpec:
    suffixes = (suffix,) if suffix else ()
    return ListSpec(id_, name, index, etf, region, suffixes, currency, country)


CRYPTO = (
    ("BTC-USD", "Bitcoin"), ("ETH-USD", "Ethereum"), ("SOL-USD", "Solana"), ("XRP-USD", "XRP"),
    ("BNB-USD", "BNB"), ("DOGE-USD", "Dogecoin"), ("ADA-USD", "Cardano"),
)  # fmt: skip

# fmt: off
# Quedan afuera los países cuyo screener está lleno de extranjeras que reportan en dólares
# igual que varias locales grandes (México, Canadá, Reino Unido, Suiza, Australia, Chile):
# ahí no hay un dato barato que las separe bien.
_COUNTRIES = [
    _country("us", "EE. UU.", ("^GSPC", "S&P 500"), ("SPY", "SPDR S&P 500"), "us", "",
             currency="USD"),
    _country("br", "Brasil", ("^BVSP", "Ibovespa"), ("EWZ", "iShares MSCI Brazil"), "br", ".SA",
             currency="BRL"),
    _country("jp", "Japón", ("^N225", "Nikkei 225"), ("EWJ", "iShares MSCI Japan"), "jp", ".T",
             currency="JPY"),
    # Zona euro: el euro deja afuera a las de EE. UU.; la sede, a las europeas de otro país.
    _country("de", "Alemania", ("^GDAXI", "DAX"), ("EWG", "iShares MSCI Germany"), "de", ".DE",
             "EUR", "Germany"),
    _country("fr", "Francia", ("^FCHI", "CAC 40"), ("EWQ", "iShares MSCI France"), "fr", ".PA",
             "EUR", "France"),
    _country("es", "España", ("^IBEX", "IBEX 35"), ("EWP", "iShares MSCI Spain"), "es", ".MC",
             "EUR", "Spain"),
    _country("it", "Italia", ("FTSEMIB.MI", "FTSE MIB"), ("EWI", "iShares MSCI Italy"), "it",
             ".MI", "EUR", "Italy"),
    _country("nl", "Países Bajos", ("^AEX", "AEX"), ("EWN", "iShares MSCI Netherlands"), "nl",
             ".AS", "EUR", "Netherlands"),
    _country("kr", "Corea del Sur", ("^KS11", "KOSPI"), ("EWY", "iShares MSCI South Korea"), "kr",
             ".KS", "KRW"),
    # En Hong Kong la mayoría son de China continental y reportan en yuanes: no se filtra.
    _country("hk", "Hong Kong", ("^HSI", "Hang Seng"), ("EWH", "iShares MSCI Hong Kong"), "hk",
             ".HK"),
    _country("tw", "Taiwán", ("^TWII", "TAIEX"), ("EWT", "iShares MSCI Taiwan"), "tw", ".TW",
             "TWD"),
    _country("in", "India", ("^NSEI", "Nifty 50"), ("INDA", "iShares MSCI India"), "in", ".NS",
             "INR"),
]
# fmt: on

SPECS = {
    s.id: s
    for s in [
        *_COUNTRIES[:2],
        # En Argentina se opera por ADR: el universo son las argentinas que cotizan en EE. UU.
        ListSpec(
            "ar",
            "Argentina",
            ("^MERV", "Merval"),
            ("ARGT", "Global X MSCI Argentina"),
            candidates=AR_ADRS,
        ),
        _COUNTRIES[2],
        ListSpec("global", "Top 50 mundial", size=50),
        ListSpec("crypto", "Cripto", fixed=CRYPTO),
        *_COUNTRIES[3:],
    ]
}
DEFAULT_LISTS = ("us", "br", "ar", "jp", "global", "crypto")


class ListSource(Protocol):
    """Lo que hace falta de Yahoo para armar una lista."""

    def screen(self, region: str, size: int, offset: int = 0) -> list[dict]:
        """Acciones de una región, de mayor a menor market cap (en la moneda local)."""

    def details(self, symbols: Sequence[str]) -> dict[str, dict]:
        """marketCap, longName y country (sede) de cada símbolo; los que fallan no vienen."""

    def usd_rates(self, currencies: Iterable[str]) -> dict[str, float]:
        """Cuántas unidades de cada moneda vale un dólar."""

    def search(self, query: str) -> list[dict]:
        """Lo que da el buscador de Yahoo: symbol, quoteType, shortname, exchange."""


def build(spec: ListSpec, source: ListSource) -> list[ListItem]:
    """Índice, ETF y las `spec.size` acciones más grandes, en ese orden."""
    if spec.fixed:
        return [ListItem(symbol=s, name=n, kind="crypto") for s, n in spec.fixed]
    items = []
    if spec.index:
        items.append(ListItem(symbol=spec.index[0], name=spec.index[1], kind="index"))
    if spec.etf:
        items.append(ListItem(symbol=spec.etf[0], name=spec.etf[1], kind="etf"))
    if spec.candidates:
        stocks = _by_cap(spec, source)
    elif spec.region:
        stocks = _country_top(spec, source)
    else:
        stocks = _global_top(spec, source)
    return items + [
        ListItem(symbol=q["symbol"], name=quote_name(q), kind="stock") for q in stocks[: spec.size]
    ]


def _by_cap(spec: ListSpec, source: ListSource) -> list[dict]:
    info = source.details(spec.candidates)
    quotes = [{**info[s], "symbol": s} for s in spec.candidates if info.get(s, {}).get("marketCap")]
    return sorted(quotes, key=lambda q: -q["marketCap"])


def _country_top(spec: ListSpec, source: ListSource) -> list[dict]:
    # Se pagina: en Brasil, por ejemplo, las primeras 250 son casi todas BDRs.
    wanted = spec.size * 5 if spec.country else spec.size
    quotes: list[dict] = []
    for page in range(MAX_PAGES):
        batch = source.screen(spec.region, PAGE, page * PAGE)
        quotes += batch
        if len(batch) < PAGE or len(pick(quotes, spec)) >= wanted:
            break
    picked = pick(quotes, spec)
    if not spec.country:
        return picked
    return _from_home(picked, spec, _names_abroad(spec.region, source), source)


def _names_abroad(region: str, source: ListSource) -> set[str]:
    """Nombres de las grandes de las otras bolsas (sin EE. UU., donde casi todas tienen ADR)."""
    names = set()
    for other, suffixes in GLOBAL_MARKETS.items():
        if suffixes is None or other == region:
            continue
        names |= {
            name_key(quote_name(q) or "") for q in source.screen(other, 100) if _listed(q, suffixes)
        }
    return names


def _from_home(quotes: list[dict], spec: ListSpec, abroad: set[str], source: ListSource):
    """Las que tienen sede en el país, hasta juntar `spec.size`.

    La sede se consulta (un pedido cada una) solo para las que también cotizan en otra
    bolsa: L'Oréal en Xetra es extranjera, ASML en Ámsterdam no, y el nombre no alcanza.
    """
    out: list[dict] = []
    checked = 0
    for q in quotes:
        if name_key(quote_name(q) or "") in abroad:
            if checked == MAX_CHECKED:
                continue
            checked += 1
            home = source.details([q["symbol"]]).get(q["symbol"], {}).get("country")
            # Si Yahoo no da el país, queda: mejor una de más que una lista vacía.
            if home not in (spec.country, None):
                continue
        out.append(q)
        if len(out) == spec.size:
            break
    return out


def _global_top(spec: ListSpec, source: ListSource) -> list[dict]:
    """Las más grandes del mundo en dólares, con el ticker de EE. UU. si tienen uno."""
    quotes = []
    for region, suffixes in GLOBAL_MARKETS.items():
        size = spec.size + 10 if suffixes is None else 25
        quotes += [q for q in source.screen(region, size) if _listed(q, suffixes)]
    # Fuera de EE. UU., las que reportan en dólares son empresas que ya están con su ticker de
    # allá (Anthropic en Xetra, Shell en Londres): repetidas con otro nombre.
    quotes = [
        q
        for q in quotes
        if q.get("exchange") in US_EXCHANGES or q.get("financialCurrency") != "USD"
    ]
    rates = source.usd_rates({currency(q) for q in quotes} - {"USD"}) | {"USD": 1.0}
    priced = [
        {**q, "_usd": q["marketCap"] / rates[currency(q)]}
        for q in quotes
        if q.get("marketCap") and rates.get(currency(q))
    ]
    priced.sort(key=lambda q: -q["_usd"])
    return unique(priced, prefer_us=True)


def pick(quotes: Iterable[dict], spec: ListSpec) -> list[dict]:
    """Las acciones del país, una por empresa, en el orden que vinieron."""
    return unique(
        (
            q
            for q in quotes
            if _listed(q, spec.suffixes or None)
            and (not spec.currency or q.get("financialCurrency") in (spec.currency, None))
        ),
        prefer_us=False,
    )


def _listed(q: dict, suffixes: tuple[str, ...] | None) -> bool:
    """Acción común de esa bolsa (None: de EE. UU.), sin OTC ni BDRs."""
    symbol = q.get("symbol", "")
    if q.get("quoteType", "EQUITY") != "EQUITY" or q.get("exchange") in OTC_EXCHANGES:
        return False
    if NOT_STOCK.search(quote_name(q) or ""):
        return False
    if suffixes is None:
        return q.get("exchange") in US_EXCHANGES
    if symbol.endswith(".SA") and not B3_LOCAL.match(symbol):
        return False
    return symbol.endswith(suffixes)


def unique(quotes: Iterable[dict], prefer_us: bool) -> list[dict]:
    """Una por empresa (PETR3/PETR4, GOOG/GOOGL, TM/7203.T), en el lugar de la primera."""
    chosen: dict[str, tuple[int, dict]] = {}
    for q in quotes:
        key = name_key(quote_name(q) or q.get("symbol", ""))
        if key not in chosen:
            chosen[key] = (len(chosen), q)
        elif _better(q, chosen[key][1], prefer_us):
            chosen[key] = (chosen[key][0], q)
    return [q for _, q in sorted(chosen.values(), key=lambda pair: pair[0])]


def _better(new: dict, old: dict, prefer_us: bool) -> bool:
    """Si gana `new`: la de EE. UU. (si se pide), después la de su bolsa local, después volumen."""
    checks = [lambda q: q.get("currency") == q.get("financialCurrency")]
    if prefer_us:
        checks.insert(0, lambda q: q.get("exchange") in US_EXCHANGES)
    for check in checks:
        if check(new) != check(old):
            return check(new)
    return (new.get("averageDailyVolume3Month") or 0) > (old.get("averageDailyVolume3Month") or 0)


def currency(q: dict) -> str:
    cur = q.get("currency") or "USD"
    return SUBUNITS.get(cur, cur)


def quote_name(q: dict) -> str | None:
    # longName es igual en todas las bolsas; shortName cambia ("SHELL PLC ORD EUR0.07").
    name = q.get("longName") or q.get("shortName")
    return " ".join(name.split()) if name else None


def name_key(name: str) -> str:
    """El nombre sin acentos, signos ni "Inc.", "Ltd.", "Class A": igual para ADR y local."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    # Sin los puntos antes de cortar: "S.A." tiene que quedar "sa" y no "s", "a".
    words = [w for w in re.split(r"[^a-z0-9]+", plain.replace(".", "")) if w not in NAME_NOISE]
    words = [w for w in words if w]
    return " ".join(words) or plain
