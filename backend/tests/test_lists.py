from app.data.lists import PAGE, SPECS, build, name_key, pick
from app.data.markets import B3, BYMA, TSE, US, market_for


def q(symbol, name, exchange, volume=0, kind="EQUITY", cap=0, cur="USD", fin=None):
    return {
        "symbol": symbol,
        "longName": name,
        "exchange": exchange,
        "averageDailyVolume3Month": volume,
        "quoteType": kind,
        "marketCap": cap,
        "currency": cur,
        "financialCurrency": fin or cur,
    }


class Source:
    def __init__(self, quotes=(), details=None, rates=None):
        self.quotes = quotes if isinstance(quotes, dict) else {None: list(quotes)}
        self.info = details or {}
        self.rates = rates or {}
        self.pages = []
        self.asked = []

    def screen(self, region, size, offset=0):
        self.pages.append((region, offset))
        rows = self.quotes.get(region, self.quotes.get(None, []))
        return rows[offset : offset + size]

    def details(self, symbols):
        self.asked += symbols
        return {s: self.info[s] for s in symbols if s in self.info}

    def usd_rates(self, currencies):
        return {c: self.rates[c] for c in currencies if c in self.rates}


def stocks(items):
    return [i.symbol for i in items if i.kind == "stock"]


def test_el_nombre_es_igual_para_el_adr_y_la_local():
    assert name_key("Taiwan Semiconductor Manufacturing Company Limited") == name_key(
        "Taiwan Semiconductor Manufacturing Co., Ltd."
    )
    assert name_key("Petróleo Brasileiro S.A. - Petrobras") == "petroleo brasileiro petrobras"


def test_en_un_pais_solo_cuenta_la_bolsa_local():
    quotes = [
        q("7203.T", "Toyota Motor Corporation", "JPX", cur="JPY"),
        q("TM", "Toyota Motor Corporation", "NYQ", fin="JPY"),
        q("6758.T", "Sony Group Corporation", "JPX", cur="JPY"),
        q("1306.T", "TOPIX ETF", "JPX", kind="ETF", cur="JPY"),
    ]
    assert [x["symbol"] for x in pick(quotes, SPECS["jp"])] == ["7203.T", "6758.T"]


def test_brasil_saltea_los_bdrs_aunque_esten_en_otra_pagina():
    bdrs = [
        q(f"X{n:03d}34.SA", f"Extranjera {n}", "SAO", cur="BRL", fin="USD") for n in range(PAGE)
    ]
    local = [
        q("PETR3.SA", "Petróleo Brasileiro S.A. - Petrobras", "SAO", 10, cur="BRL"),
        q("PETR4.SA", "Petróleo Brasileiro S.A. - Petrobras", "SAO", 90, cur="BRL"),
        q("VALE3.SA", "Vale S.A.", "SAO", cur="BRL"),
    ]
    source = Source(bdrs + local)
    items = build(SPECS["br"], source)
    # De las dos clases queda la de más volumen.
    assert stocks(items) == ["PETR4.SA", "VALE3.SA"]
    assert source.pages == [("br", 0), ("br", PAGE)]


def test_eeuu_descarta_las_empresas_que_reportan_en_otra_moneda():
    source = Source(
        [
            q("NVDA", "NVIDIA", "NMS"),
            q("TSM", "TSMC", "NYQ", fin="TWD"),
            q("AAPL", "Apple", "NMS"),
            q("TCEHY", "Tencent", "PNK"),
        ]
    )
    assert [i.symbol for i in build(SPECS["us"], source)] == ["^GSPC", "SPY", "NVDA", "AAPL"]


def test_alemania_descarta_por_moneda_y_por_sede():
    quotes = [
        q("APC.DE", "Apple Inc.", "GER", cur="EUR", fin="USD"),
        q("SAP.DE", "SAP SE", "GER", cur="EUR"),
        q("SAPG.MI", "SAP SE", "MIL", cur="EUR"),
        q("MOH.DE", "LVMH Moët Hennessy Louis Vuitton", "GER", cur="EUR"),
        q("MC.PA", "LVMH Moët Hennessy Louis Vuitton", "PAR", cur="EUR"),
        q("SIE.DE", "Siemens Aktiengesellschaft", "GER", cur="EUR"),
        q("CAG.DE", "Crédit Agricole S.A. 1.4% BDS 20/07/2027", "GER", cur="EUR"),
    ]
    home = {"SAP.DE": "Germany", "MOH.DE": "France"}
    source = Source(quotes, {s: {"country": c} for s, c in home.items()})
    assert stocks(build(SPECS["de"], source)) == ["SAP.DE", "SIE.DE"]
    # Solo se consulta la sede de las que también cotizan en otra bolsa.
    assert source.asked == ["SAP.DE", "MOH.DE"]


def test_el_top_mundial_compara_en_dolares_y_prefiere_el_ticker_de_eeuu():
    source = Source(
        {
            "us": [
                q("NVDA", "NVIDIA Corporation", "NMS", cap=4e12),
                q("TSM", "Taiwan Semiconductor Manufacturing Company Limited", "NYQ", cap=1.5e12,
                  fin="TWD"),
                q("TCEHY", "Tencent Holdings Limited", "PNK", cap=6e11),
            ],
            "tw": [
                q("2330.TW", "Taiwan Semiconductor Manufacturing Company Limited", "TAI",
                  cap=4.8e13, cur="TWD"),
            ],
            # En wones Samsung parece la más grande del mundo; en dólares, no.
            "kr": [q("005930.KS", "Samsung Electronics Co., Ltd.", "KSC", cap=1.1e15, cur="KRW")],
            "sa": [q("2222.SR", "Saudi Arabian Oil Company", "SAU", cap=6e12, cur="SAR")],
            "gb": [q("SHELL.XC", "Shell plc", "CXE", cap=2e11, cur="GBp")],
            "de": [q("1NVD.DE", "NVIDIA Corp R", "GER", cap=3.4e12, cur="EUR", fin="USD")],
        },
        rates={"TWD": 32, "KRW": 1400, "SAR": 3.75, "GBP": 0.8, "EUR": 0.85},
    )  # fmt: skip
    assert stocks(build(SPECS["global"], source)) == ["NVDA", "2222.SR", "TSM", "005930.KS"]


def test_argentina_ordena_sus_adrs_por_market_cap():
    source = Source(
        details={
            "YPF": {"marketCap": 15e9, "longName": "YPF"},
            "MELI": {"marketCap": 100e9, "longName": "MercadoLibre"},
            "GGAL": {"marketCap": 8e9, "longName": "Galicia"},
        }
    )
    assert stocks(build(SPECS["ar"], source)) == ["MELI", "YPF", "GGAL"]


def test_el_top_se_corta_en_el_tamano_de_la_lista():
    quotes = [q(f"{n:04d}.T", f"Empresa {n}", "JPX", cur="JPY") for n in range(30)]
    assert len(stocks(build(SPECS["jp"], Source(quotes)))) == 10


def test_cada_simbolo_va_con_el_horario_de_su_bolsa():
    assert market_for("PETR4.SA") is B3
    assert market_for("^BVSP") is B3
    assert market_for("^MERV") is BYMA
    assert market_for("7203.T") is TSE
    assert market_for("BRK-B") is US
    assert market_for("2222.SR").name == "Arabia Saudita"


def test_las_cripto_operan_siempre_y_brk_b_sigue_siendo_de_eeuu():
    from datetime import UTC, datetime

    from app.data.markets import CRYPTO

    assert market_for("BTC-USD") is CRYPTO and market_for("eth-usd") is CRYPTO
    assert market_for("BRK-B") is US
    sunday_night = datetime(2026, 12, 20, 23, 30, tzinfo=UTC)
    assert CRYPTO.is_open(sunday_night) and not US.is_open(sunday_night)
