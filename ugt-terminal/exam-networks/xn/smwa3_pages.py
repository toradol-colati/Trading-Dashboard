"""SMWA 3: the tabs written from the registry of the announced pumps (xn/data/smwa3_pumps.csv), from the
campaigns of BitcoinTalk (xn/data/smwa3_bounties.csv) and from the study (results/smwa3/study.json).

Nothing here downloads: the numbers of the last 30 days of a token come from the daily step, which
passes them as a dictionary (see `today_blocks`)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from . import blocks as B
from . import config, pumps
from .util import UTC, cap, fmt_num, fmt_pct, fmt_usd, i_num, il_day, il_pct, read_json, times

EXCHANGE = {"binance": "Binance", "yobit": "YoBit", "cryptopia": "Cryptopia", "bittrex": "Bittrex", "kucoin": "KuCoin",
            "hotbit": "Hotbit", "pancakeswap": "PancakeSwap", "gate.io": "Gate.io", "coinexchange": "CoinExchange",
            "hitbtc": "HitBTC", "crex24": "Crex24", "coineal": "Coineal"}
FLAG = {"early": "anticipato a chi paga", "late": "annuncio in ritardo", "futures": "sui futures"}
PAID = {"SIGNATURE": "firma nel forum", "ARTICLE": "articoli", "BLOG": "blog", "TRANSLATION": "traduzioni", "VIDEO": "video",
        "TWITTER": "Twitter", "FACEBOOK": "Facebook", "TELEGRAM": "Telegram", "YOUTUBE": "YouTube", "REDDIT": "Reddit",
        "LINKEDIN": "LinkedIn", "MEDIUM": "Medium", "INSTAGRAM": "Instagram", "DISCORD": "Discord"}
SOURCES = ("Fonti. Annunci: archivio che accompagna Mahrous e Di Pietro, «PumpSense», IEEE ICBC 2026 (Zenodo, "
           "doi:10.5281/zenodo.19616802, licenza MIT). Campagne: Zilius, Spiliotopoulos e van Moorsel, «A Dataset of Coordinated "
           "Cryptocurrency-Related Social Media Campaigns», ICWSM 2023 (Zenodo, doi:10.5281/zenodo.7813450, licenza CC BY 4.0); "
           "di ogni campagna sono tenuti solo date, conteggi, lavori pagati e nomi dei token. Prezzi: archivio pubblico di Binance (data.binance.vision).")


def study() -> dict | None:
    """The study computed once by tools/smwa3_build.py, or None when the package does not hold it whole."""
    s = read_json(config.RESULTS / "smwa3" / "study.json", None)
    ok = isinstance(s, dict) and s.get("check") and (s.get("scan") or {}).get("chosen") and s.get("events")
    return s if ok else None


def thresholds(s: dict) -> tuple[float, float]:
    """Jump and multiple of the volume that make a sudden jump, as chosen by the study."""
    c = s["scan"]["chosen"]
    return float(c["jump"]), float(c["volume"])


def exchange_name(x: str) -> str:
    return EXCHANGE.get(x) or ("non indicato" if x in ("", "exchange") else x)


def pct(x: float | None, digits: int = 0) -> str:
    return fmt_pct(x, digits)


def signed(x: float | None, digits: int = 1) -> str:
    """A return as text: +12.3%, −4.0%."""
    if x is None:
        return "n.d."
    v = round(100 * x, digits)
    return ("+" if v > 0 else "−" if v < 0 else "") + fmt_num(abs(v), digits) + "%"


def utc(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%d %H:%M")


def at(ts: float) -> str:
    """An instant inside a sentence: alle 07:59 UTC del 24 dicembre 2026."""
    t = datetime.fromtimestamp(ts, UTC)
    return f"alle {t.strftime('%H:%M')} UTC {il_day(t, 'di')}"


def of_total(n: int, total: int) -> str:
    return f"{fmt_num(n)} su {fmt_num(total)}"


# ------------------------------------------------------------------------------------------
# the archive, by token
# ------------------------------------------------------------------------------------------
class Archive:
    """Pumps and campaigns of the package, by token."""

    def __init__(self) -> None:
        self.pumps = pumps.registry()
        self.by_token: dict[str, list[dict]] = {}
        for r in self.pumps:
            self.by_token.setdefault(r["base"], []).append(r)
        self.campaigns: dict[str, list[dict]] = {}
        for c in pumps.bounties():
            for k in c["tokens"]:
                self.campaigns.setdefault(k, []).append(c)

    def tokens(self) -> list[str]:
        return sorted(self.by_token, key=lambda k: (-len(self.by_token[k]), k))


UNCHECKED = {
    "exchange": "nessun prezzo al minuto per questo exchange: l'archivio dice solo che la sigla è stata annunciata",
    "futures": "annunciato sui futures: non confrontato con i prezzi a pronti",
    "clock": "non confrontato con i prezzi: senza gli annunci di questa stessa coppia l'orologio del gruppo non si ricava, "
             "e l'ora non può venire dai prezzi del pump che si vuole verificare",
    "prices": "non confrontato con i prezzi: attorno a quell'ora l'archivio di Binance non ha i minuti della coppia",
}


def pump_table(rows: list[dict]) -> dict:
    out = []
    for r in sorted(rows, key=lambda r: (r["time"] or r["day"]), reverse=True):
        detail = [{"label": "Gruppi", "text": ", ".join(r["groups"])}]
        if r["jump"] is not None:
            text = f"al minuto annunciato {signed(r['jump'])} con volume {times(r['volume'], 'volta', 'volte')} il solito"
            if r["peak"] is not None:
                text += f"; massimo {signed(r['peak'])} " + ("nel primo minuto" if not r["peak_minutes"] else f"dopo {times(r['peak_minutes'], 'minuto', 'minuti')}")
            if r["after_30"] is not None:
                text += f"; dopo 30 minuti {signed(r['after_30'])} per chi ha comprato alla chiusura del primo minuto"
            detail.append({"label": "Prezzi", "text": text})
        elif r.get("unchecked") in UNCHECKED:
            detail.append({"label": "Prezzi", "text": UNCHECKED[r["unchecked"]]})
        if not r["time"]:
            detail.append({"label": "Ora", "text": "l'orologio del gruppo non è noto: il giorno è quello scritto dal gruppo, l'ora manca"})
        seen = None if r["shown"] is None else {"label": "sì", "tone": "warn"} if r["shown"] else {"label": "no", "tone": "muted"}
        out.append({"day": r["day"], "hour": r["time"][11:16] if r["time"] else None, "exchange": exchange_name(r["exchange"]),
                    "pair": r["base"] + ("/" + r["quote"] if r["quote"] else ""), "groups": len(r["groups"]),
                    "jump": None if r["jump"] is None else 100 * r["jump"], "volume": r["volume"], "seen": seen,
                    "note": ", ".join(FLAG[f] for f in r["flags"] if f in FLAG) or None, "_detail": detail})
    return B.table("Pump annunciati nell'archivio", [
        B.col("day", "Giorno", "date"), B.col("hour", "Ora UTC", "mono", hide_mobile=True), B.col("exchange", "Exchange"),
        B.col("pair", "Coppia", "mono"), B.col("groups", "Gruppi", "int", hide_mobile=True, help="gruppi Telegram che lo hanno annunciato: i nomi aprendo la riga"),
        B.col("jump", "Salto", "pct", digits=1, help="salita del prezzo nei cinque minuti dall'annuncio (solo Binance)"),
        B.col("volume", "Volume ×", "num", digits=0, hide_mobile=True, help="volume degli stessi cinque minuti contro quello solito della coppia"),
        B.col("seen", "Nei prezzi", "badge", help="sì: al minuto annunciato salto e volume superano quelli del 99% dei momenti qualsiasi"),
        B.col("note", "Nota", hide_mobile=True)],
        out, sort="day", page=15 if len(out) > 15 else None, empty="Nessun pump annunciato con questa sigla.",
        note="Sugli exchange diversi da Binance non ci sono prezzi al minuto: resta il solo annuncio. La stessa sigla può indicare "
             "monete diverse su exchange diversi o ad anni di distanza.")


def campaign_table(rows: list[dict]) -> dict:
    out = []
    for c in sorted(rows, key=lambda c: c["start"], reverse=True):
        paid = [PAID.get(x, x.capitalize()) for x in (c.get("reward") or "").split(",") if x]
        out.append({"start": c["start"], "end": c["end"], "names": ", ".join(c["tokens"]), "category": c.get("category") or None,
                    "replies": c["replies"], "views": c["views"], "paid": ", ".join(paid) or None,
                    "thread": {"href": f"https://bitcointalk.org/index.php?topic={c['thread']}", "label": "apri"}})
    return B.table("Campagne a pagamento su BitcoinTalk che nominano la sigla", [
        B.col("start", "Inizio", "date"), B.col("end", "Ultimo messaggio", "date", hide_mobile=True), B.col("names", "Nomi nella campagna"),
        B.col("category", "Tipo", hide_mobile=True), B.col("replies", "Risposte", "int", hide_mobile=True),
        B.col("views", "Visite", "int", hide_mobile=True), B.col("paid", "Lavori pagati", hide_mobile=True), B.col("thread", "Discussione", "link")],
        out, sort="start", page=10 if len(out) > 10 else None,
        note="Una campagna paga in token chi scrive del progetto sui social o nel forum. Il confronto è sulla sola sigla, o sul nome: i nomi "
             "accanto dicono di quale progetto si tratta, e va controllato che sia lo stesso.")


# ------------------------------------------------------------------------------------------
# the last 30 days of a token
# ------------------------------------------------------------------------------------------
def episode_rows(episodes: list[dict]) -> list[dict]:
    out = []
    for e in sorted(episodes, key=lambda e: e["time"], reverse=True):
        s = pumps.signs(e)
        n = sum(1 for v in s.values() if v)
        out.append({"when": utc(e["spike"]), "jump": 100 * e["jump"], "volume": e["volume"],
                    "round": {"label": "sì", "tone": "warn"} if s["round"] else {"label": "no", "tone": "muted"},
                    "back": None if e["back"] is None else 100 * min(e["back"], 9.99), "runup": None if e["runup"] is None else 100 * e["runup"],
                    "signs": f"{n} su 3"})
    return out


def today_blocks(t: dict, s: dict) -> list[dict]:
    """The last 30 days of a followed token. t: {token, pair, first, last (seconds), episodes, strongest
    ({time, jump, volume} or None), usd (median daily volume or None), listed (YYYY-MM or None), live_error, quiet}."""
    jump_min, volume_min = thresholds(s)
    if t.get("error"):
        return [B.notice(f"I prezzi di {t.get('pair') or t['token']} non sono stati letti: {t['error']}.", "error")]
    if not t.get("pair"):
        return [B.notice(f"{t['token']} non ha una coppia scambiata su Binance in questi giorni tra USDT, FDUSD, USDC e BTC: "
                         f"i segni di oggi non sono leggibili.", "warn")]
    if not t.get("last"):
        return [B.notice(f"Nessun prezzo di {t['pair']} negli ultimi 30 giorni nell'archivio di Binance.", "warn")]
    out = []
    if t.get("live_error"):
        out.append(B.notice(f"Le ultime ore non sono state lette ({t['live_error']}). I prezzi arrivano fino {at(t['last'])}.", "warn"))
    elif t.get("quiet"):
        out.append(B.notice(f"Binance non riporta scambi di {t['pair']} dopo le {at(t['last'])[5:]}: la coppia può essere sospesa.", "warn"))
    rows = episode_rows(t["episodes"])
    title = f"Salti improvvisi di {t['pair']} su Binance, {il_day(utc(t['first']), 'da')} {il_day(utc(t['last']), 'a')}"
    out.append(B.table(title, [
        B.col("when", "Quando (UTC)", "mono"), B.col("jump", "Salto", "pct", digits=1), B.col("volume", "Volume ×", "num", digits=0),
        B.col("round", "Ora tonda", "badge", help="il minuto più scambiato cade entro un minuto dall'ora o dalla mezz'ora"),
        B.col("back", "Restituito", "pct", digits=0, hide_mobile=True, help="quota del salto persa entro un'ora dal massimo"),
        B.col("runup", "Nell'ora prima", "pct", digits=1, hide_mobile=True, help="movimento del prezzo nell'ora che precede il salto"),
        B.col("signs", "Segni", hide_mobile=True)],
        rows, sortable=False,
        empty=f"Nessun salto improvviso: in nessun minuto il prezzo è salito {il_pct(jump_min, 0, 'di')} in cinque minuti con un volume "
              f"{fmt_num(volume_min)} volte il solito."))
    lines = []
    st = t.get("strongest")
    if st and not rows:
        lines.append(f"Il minuto più forte del periodo: {signed(st['jump'])} in cinque minuti con un volume {fmt_num(st['volume'], 1)} volte il solito, "
                     f"{at(st['time'])}.")
    size = s.get("size") or {}
    if t.get("usd") is not None:
        line = f"Volume giornaliero mediano della coppia negli ultimi 30 giorni: {fmt_usd(t['usd'])}."
        if size.get("limit_usd"):
            limit = size["limit_usd"]
            line += (f" Questa coppia è {'sotto' if t['usd'] < limit else 'sopra'} la soglia di {fmt_usd(limit)} al giorno. Sotto la soglia: "
                     f"{il_pct(size['before']['under'])} delle coppie annunciate nell'archivio prima del {size['split'][:4]}"
                     + (f", {il_pct(size['after']['under'])} di quelle dopo" if size["after"].get("under") is not None else "")
                     + f", {il_pct(size['all_pairs_under'])} di tutte le coppie in BTC di Binance.")
        lines.append(line)
    if lines:
        out.append(B.text(None, lines))
    return out


def token_blocks(key: str, a: Archive, s: dict, today: dict | None) -> list[dict]:
    """The page of one token: what the archive says, and for a followed token the last 30 days."""
    rows = a.by_token.get(key, [])
    camps = a.campaigns.get(key, [])
    exch: dict[str, int] = {}
    groups: set[str] = set()
    for r in rows:
        exch[r["exchange"]] = exch.get(r["exchange"], 0) + 1
        groups |= set(r["groups"])
    days = sorted(r["day"] for r in rows)
    top = sorted(exch.items(), key=lambda kv: -kv[1])
    out: list[dict] = [B.kpis([
        B.kpi("Pump in archivio", fmt_num(len(rows)), f"dal {days[0][:4]} al {days[-1][:4]}" if rows and days[0][:4] != days[-1][:4]
              else (f"nel {days[0][:4]}" if rows else "nessun annuncio con questa sigla"), "warn" if rows else None),
        B.kpi("Exchange", exchange_name(top[0][0]) if top else "—", ", ".join(f"{exchange_name(k)} {n}" for k, n in top[:3]) if len(top) > 1 else None),
        B.kpi("Gruppi", fmt_num(len(groups)), "che lo hanno annunciato" if groups else None),
        B.kpi("Campagne", fmt_num(len(camps)), "su BitcoinTalk, 2016-2022" if camps else "nessuna su BitcoinTalk"),
    ])]
    if today is not None:
        out += today_blocks(today, s)
        listed = today.get("listed")
        early = [r for r in rows if listed and r["day"][:7] < listed and r["exchange"] != "binance"]
        if early:
            out.append(B.notice(f"{of_total(len(early), len(rows))} pump di questa sigla sono su altri exchange e precedono {listed[5:7]}/{listed[:4]}, il primo mese "
                                f"di {today['pair']} su Binance: può trattarsi di un'altra moneta con la stessa sigla.", "warn"))
    else:
        out.append(B.notice("Token non seguito: i prezzi degli ultimi 30 giorni non sono letti. Per seguirlo va aggiunto nel riquadro in alto."))
    if rows:
        out.append(pump_table(rows))
    else:
        first, last = s["source"]["first"][:4], s["source"]["last"][:4]
        out.append(B.text(None, [f"Nessun gruppo dell'archivio ha annunciato un pump con questa sigla. L'archivio copre {fmt_num(s['source']['groups'])} gruppi "
                                 f"Telegram dal {first} al {last}: l'assenza non dice che il token non sia mai stato spinto."]))
    if camps:
        out.append(campaign_table(camps))
    return out


# ------------------------------------------------------------------------------------------
# tab Segni
# ------------------------------------------------------------------------------------------
def signs_blocks(s: dict) -> list[dict]:
    jump_min, volume_min = thresholds(s)
    sc = s["scan"]
    ch, sg = sc["chosen"], sc["signs"]
    mh = s["events"]["minute_of_hour"]
    b = s["buyer"]

    year = sc["split"][:4]

    def found(d: dict) -> str:
        return f"{pct(d['before']['found'])} prima del {year}, {pct(d['after']['found'])} dopo"

    def false(d: dict) -> str:
        return f"{fmt_num(100 * d['before']['false_rate'], 1)} prima del {year}, {fmt_num(100 * d['after']['false_rate'], 1)} dopo"

    def sign(key: str) -> tuple[str, str]:
        x = sg["all"][key]
        return f"{pct(x['pumps'])} ({pct(sg['before'][key]['pumps'])} prima del {year}, {pct(sg['after'][key]['pumps'])} dopo)", pct(x["control"])

    rows = [{"sign": "Salto e volume insieme",
             "how": f"il prezzo sale almeno {il_pct(jump_min, 0, 'di')} in cinque minuti con un volume almeno {fmt_num(volume_min)} volte il solito",
             "pumps": f"{pct(ch['all']['found'])} dei pump trovati senza conoscerne l'ora ({found(ch)})",
             "others": f"{fmt_num(100 * ch['all']['false_rate'], 1)} episodi ogni 100 giorni di controllo ({false(ch)})"}]
    r, o = sign("round")
    rows.append({"sign": "Partenza all'ora tonda", "how": "il minuto più scambiato cade entro un minuto dall'ora o dalla mezz'ora",
                 "pumps": r, "others": f"{o} degli altri salti improvvisi; {pct(mh['expected'])} per caso"})
    r, o = sign("back")
    rows.append({"sign": "Salto restituito", "how": "almeno metà del salto è persa entro un'ora dal massimo", "pumps": r,
                 "others": f"{o} degli altri salti improvvisi"})
    r, o = sign("runup")
    rows.append({"sign": "Salita nell'ora prima", "how": f"il prezzo era già salito {il_pct(pumps.RUNUP_MIN, 0, 'di')} nell'ora che precede", "pumps": r,
                 "others": f"{o} degli altri salti improvvisi; {pct(b['moved_runup_over'])} dei momenti qualsiasi"})
    size = s.get("size")
    if size:
        rows.append({"sign": "Coppia poco scambiata", "how": f"volume giornaliero mediano del mese prima sotto {fmt_usd(size['limit_usd'])}",
                     "pumps": f"{pct(size['before']['under'])} prima del {year} (la soglia è scelta lì), {pct(size['after']['under'])} dopo",
                     "others": f"{pct(size['all_pairs_under'])} di tutte le coppie in BTC di Binance negli stessi mesi"})
    n_p, n_c = sg["all"]["pump_episodes"], sg["all"]["control_episodes"]
    out = [B.table("I segni, nei pump dell'archivio e altrove", [
        B.col("sign", "Segno"), B.col("how", "Come si legge", hide_mobile=True), B.col("pumps", "Nei pump di Binance dell'archivio"),
        B.col("others", "Altrove")], rows, sortable=False,
        note=f"Giorni di controllo: la stessa coppia una, due, tre e quattro settimane prima di ogni pump, esclusi i giorni vicini a un altro pump "
             f"dell'archivio ({fmt_num(ch['all']['control_days'])} giorni). Gli ultimi tre segni sono letti {i_num(n_p, 'su')} pump trovati e "
             f"{i_num(n_c, 'su')} salti improvvisi dei giorni di controllo.")]
    lines = [
        f"Le due soglie del salto improvviso sono scelte sui pump precedenti al {year}: tra le {fmt_num(len(sc['grid_before']))} coppie di soglie provate, "
        f"quella che trova più pump lasciando al più {fmt_num(100 * sc['max_false'])} episodio ogni 100 giorni di controllo. È una scelta severa: trova "
        f"{il_pct(ch['before']['found'])} dei pump prima del {year} e {il_pct(ch['after']['found'])} dopo; con soglie più basse i pump trovati salgono e i falsi "
        f"allarmi con loro (la tabella completa è nella scheda Verifica).",
        f"Dei tre segni letti su un salto improvviso, a distinguere un pump è l'ora: {il_pct(sg['all']['round']['pumps'])} dei pump parte allo scoccare "
        f"dell'ora o della mezz'ora, contro {il_pct(sg['all']['round']['control'])} degli altri salti. Il salto restituito è comune a tutti i salti "
        f"improvvisi, pump o no: dice che cosa aspetta chi compra, non chi ha spinto. La salita nell'ora prima è più frequente negli altri salti "
        f"({pct(sg['all']['runup']['control'])}) che nei pump ({pct(sg['all']['runup']['pumps'])}).",
        f"Tra i salti dei giorni di controllo, {il_pct(sg['all']['round']['control'])} parte all'ora tonda, contro {il_pct(mh['expected'])} atteso per caso: "
        f"una parte è con ogni probabilità fatta di pump di gruppi che l'archivio non copre, e i falsi allarmi veri sono meno di quelli contati.",
    ]
    if size:
        lines.append(f"La taglia separa poco: sotto la soglia stanno anche {fmt_num(100 * size['all_pairs_under'])} coppie in BTC di Binance su 100. Dice però "
                     f"dove i gruppi scelgono: in mediana, la coppia annunciata supera per scambi solo {fmt_num(100 * size['median_rank'])} coppie in BTC su 100 "
                     f"del suo mese.")
    out.append(B.text("Lettura", lines))
    return out


def followed_table(tokens: list[dict], a: Archive, s: dict) -> dict:
    """One line per followed token, with the numbers of today."""
    size = (s.get("size") or {}).get("limit_usd")
    rows = []
    for t in tokens:
        last = max(t["episodes"], key=lambda e: e["time"]) if t.get("episodes") else None
        st = t.get("strongest")
        rows.append({"token": t["token"], "from": ", ".join(t["origin"]), "pair": t.get("pair") or None,
                     "through": utc(t["last"]) if t.get("last") else None, "episodes": len(t["episodes"]) if t.get("last") and not t.get("error") else None,
                     "last": utc(last["spike"]) if last else None,
                     "strongest": None if not st else 100 * st["jump"], "strongest_volume": None if not st else st["volume"],
                     "usd": t.get("usd"),
                     "size": None if t.get("usd") is None or not size else ({"label": "sotto la soglia", "tone": "info"} if t["usd"] < size else {"label": "sopra la soglia", "tone": "muted"}),
                     "archive": len(a.by_token.get(t["token"], [])), "campaigns": len(a.campaigns.get(t["token"], []))})
    return B.table("Token seguiti: i valori di oggi", [
        B.col("token", "Token", "mono"), B.col("from", "Perché", hide_mobile=True), B.col("pair", "Coppia letta", "mono", hide_mobile=True),
        B.col("episodes", "Salti improvvisi", "int", help="negli ultimi 30 giorni"), B.col("last", "Ultimo (UTC)", "mono", hide_mobile=True),
        B.col("strongest", "Minuto più forte", "pct", digits=1, help="la salita più alta in cinque minuti negli ultimi 30 giorni"),
        B.col("strongest_volume", "con volume ×", "num", digits=1, hide_mobile=True),
        B.col("usd", "Volume al giorno", "usd", hide_mobile=True), B.col("size", "Taglia", "badge", hide_mobile=True,
                                                                           help=None if not size else f"rispetto a {fmt_usd(size)} al giorno: la soglia della riga «Coppia poco scambiata», nella tabella dei segni qui sotto"),
        B.col("archive", "Pump in archivio", "int"), B.col("campaigns", "Campagne", "int", hide_mobile=True),
        B.col("through", "Prezzi fino al (UTC)", "mono", hide_mobile=True)],
        rows, sort="episodes", empty="Nessun token seguito: la watchlist delle notizie è vuota e non ci sono cripto tra le posizioni.",
        note="Seguiti: i token della watchlist delle notizie, le cripto tra le posizioni e quelli aggiunti a mano nella scheda Cerca. "
             "Una riga senza coppia è una sigla che Binance non scambia.")


# ------------------------------------------------------------------------------------------
# tab Gruppi
# ------------------------------------------------------------------------------------------
def clock_text(g: dict) -> str | None:
    hours = sorted(g.get("clocks") or {}, key=lambda h: -g["clocks"][h])
    if not hours or g.get("clock_from") in (None, "stesso pump"):
        return None
    return " e ".join(f"UTC{int(h):+d}" for h in hours)


def groups_blocks(s: dict) -> list[dict]:
    net = s.get("network")
    groups = [g for g in s["groups"] if g["pumps"]]
    ev = s["events"]
    out: list[dict] = []
    by_name = {g["group"]: g for g in (net or {}).get("groups", [])}
    if net:
        f = net["facts"]
        out.append(B.kpis([
            B.kpi("Gruppi", fmt_num(len(groups)), f"{fmt_num(f['groups'])} con l'ora degli annunci"),
            B.kpi("Pump di più gruppi", pct(f["crowded"] / f["events"]), f"{of_total(f['crowded'], f['events'])} con l'ora"),
            B.kpi("Legami", fmt_num(f["kept"]), f"su {fmt_num(f['pairs_shared'])} coppie con pump in comune"),
            B.kpi("Comunità", fmt_num(f["communities"]), f"{fmt_num(f['linked'])} gruppi collegati"),
        ]))
        nodes_in = net["groups"]
        size = B.unit([g["pumps"] for g in nodes_in])
        nodes = [{"id": g["group"], "label": g["group"], "x": g["x"], "y": g["y"], "size": 0.12 + 0.88 * size[i], "group": g["community"],
                  "show": g["degree"] > 0,
                  "title": f"{g['group']}: {fmt_num(g['pumps'])} pump, {fmt_num(g['crowd'])} annunciati anche da altri"} for i, g in enumerate(nodes_in)]
        w = B.unit([k["shared"] for k in net["links"]])
        edges = [{"s": k["a"], "t": k["b"], "w": w[i]} for i, k in enumerate(net["links"])]
        legend = [{"label": f"comunità {c['community']} · {fmt_num(c['size'])} gruppi", "group": c["community"]} for c in net["communities"]]
        lone = net.get("lone") or {}
        captions = []
        if lone.get("n"):
            legend.append({"label": "senza legami tenuti", "group": 0})
            captions.append({"x": lone["x"], "y": lone["y"], "text": f"{fmt_num(lone['n'])} gruppi senza legami tenuti (i nomi nella tabella sotto)"})
        out.append(B.network(
            "Chi annuncia insieme a chi", nodes, edges, legend=legend, id="smwa3-groups", captions=captions,
            note=f"Nodo = gruppo Telegram, grande quanto i pump annunciati. Legame = i due gruppi hanno annunciato gli stessi pump (stessa coppia sullo "
                 f"stesso exchange, entro dieci minuti) più spesso di quanto darebbe il caso tra due gruppi con quella attività negli stessi giorni; "
                 f"spessore = pump in comune. Prova ipergeometrica al livello {il_pct(f['alpha'], 0, 'di')} diviso per le {fmt_num(f['pairs_tested'])} "
                 f"coppie provate. Con i gruppi scambiati a caso tra gli annunci dello stesso anno i legami tenuti sono in media "
                 f"{fmt_num(f['shuffled_mean'], 1)}."))
    rows = []
    for g in groups:
        n = by_name.get(g["group"], {})
        top = sorted(g["exchanges"].items(), key=lambda kv: -kv[1])
        detail = [{"label": "Exchange", "text": ", ".join(f"{exchange_name(k)} {fmt_num(v)}" for k, v in top)},
                  {"label": "Periodo", "text": f"messaggi {il_day(g['first'], 'da')} {il_day(g['last'], 'a')}; {times(g['messages'], 'messaggio', 'messaggi')}, {times(g['labelled'], 'etichettato come annuncio', 'etichettati come annunci')}"}]
        clock = clock_text(g)
        if clock:
            detail.append({"label": "Orologio", "text": f"{clock}, trovato " + ("dai prezzi" if g["clock_from"] == "prezzi" else "dagli annunci in comune con altri gruppi")
                           + (f" ({fmt_num(g['votes'])} annunci chiari)" if g["clock_from"] == "prezzi" else "")})
        else:
            detail.append({"label": "Orologio", "text": "non trovato: degli annunci di questo gruppo si conosce il giorno, non l'ora"})
        rows.append({"group": g["group"], "pumps": g["pumps"], "alone": 100 * g["alone"] / g["pumps"], "exchange": exchange_name(top[0][0]),
                     "clock": clock, "checked": g["checked"] or None, "shown": 100 * g["shown"] / g["checked"] if g["checked"] else None,
                     "first": f"{fmt_num(n['first'])} su {fmt_num(n['crowd'])}" if n.get("crowd") else None, "community": n.get("community") or None, "_detail": detail})
    out.append(B.table("I gruppi dell'archivio", [
        B.col("group", "Gruppo"), B.col("pumps", "Pump", "int"), B.col("alone", "Da solo", "pct", digits=0, hide_mobile=True, help="pump che nessun altro gruppo dell'archivio ha annunciato"),
        B.col("exchange", "Exchange", hide_mobile=True), B.col("clock", "Orologio", "mono", hide_mobile=True, help="quanto l'orario dei messaggi è avanti rispetto a UTC"),
        B.col("checked", "Confrontati", "int", hide_mobile=True, help="pump su Binance confrontati con i prezzi"),
        B.col("shown", "Visti nei prezzi", "pct", digits=0, help="quota dei confrontati che mostra il salto al minuto annunciato"),
        B.col("first", "Scrive per primo", "mono", align="right", hide_mobile=True, help="nei pump annunciati anche da altri: quante volte il suo annuncio è il primo, anche a pari merito"),
        B.col("community", "Comunità", "int", hide_mobile=True)],
        rows, sort="pumps", page=20, search=True))
    if net and net["links"]:
        links = []
        for k in net["links"]:
            lead, n = (k["a"], k["a_first"]) if k["a_first"] >= k["b_first"] else (k["b"], k["b_first"])
            ties = k["shared"] - k["a_first"] - k["b_first"]
            if k["a_first"] == k["b_first"]:
                who = f"nessuno dei due: {times(k['a_first'], 'volta', 'volte')} l'uno, {fmt_num(k['b_first'])} l'altro" + (f", {fmt_num(ties)} nello stesso secondo" if ties else "")
            else:
                who = f"{lead} in {of_total(n, k['shared'])}" + (f", {fmt_num(ties)} nello stesso secondo" if ties else "")
            links.append({"a": k["a"], "b": k["b"], "shared": k["shared"], "expected": k["expected"], "who": who,
                          "lag": abs(k["lag"]) if k.get("lag") is not None else None})
        out.append(B.table("I legami tenuti", [
            B.col("a", "Gruppo"), B.col("b", "Gruppo"), B.col("shared", "Pump in comune", "int"),
            B.col("expected", "Attesi per caso", "num", digits=1, hide_mobile=True), B.col("who", "Chi scrive prima", hide_mobile=True),
            B.col("lag", "Distacco (s)", "num", digits=0, hide_mobile=True, help="distacco mediano in secondi tra i due annunci")],
            links, sort="shared"))
    if net:
        f = net["facts"]
        coms = "; ".join(f"{c['community']}) " + ", ".join(c["groups"]) for c in net["communities"])
        solo = s["events"]["one_group"]
        out.append(B.text("Lettura", [
            f"{cap(i_num(ev['all'], 'di'))} pump dell'archivio, {fmt_num(solo)} sono annunciati da un solo gruppo; il più affollato da {fmt_num(ev['most_groups'])}. "
            f"I gruppi che annunciano insieme più di quanto il caso spieghi formano {fmt_num(f['communities'])} comunità (Louvain sui pump in comune, "
            f"modularità {fmt_num(f['modularity'], 2)}; {il_pct(f['weight_inside'])} dei pump in comune resta dentro una comunità): {coms}.",
            "Dentro un legame conta chi scrive prima. Dove un gruppo precede sempre l'altro di alcuni secondi, la lettura più semplice è che il secondo "
            "ripeta l'annuncio del primo; dove i due si alternano o scrivono nello stesso secondo, che lo ricevano entrambi da una stessa regia.",
            f"Più gruppi annunciano un pump, più il prezzo si muove: salto mediano {il_pct(s['crowd']['table'][0]['jump'], 0, 'di')} con un gruppo, "
            f"{il_pct(s['crowd']['table'][1]['jump'], 0, 'di')} con due o tre, {il_pct(s['crowd']['table'][2]['jump'], 0, 'di')} con quattro o più "
            f"(correlazione di rango {fmt_num(s['crowd']['spearman'], 2)} sui pump di Binance confrontati con i prezzi).",
            f"I gruppi senza legami non sono per questo isolati: l'archivio copre {fmt_num(s['source']['groups'])} gruppi, e chi annuncia con gruppi rimasti "
            f"fuori qui risulta solo."]))
    return out


# ------------------------------------------------------------------------------------------
# tab Verifica
# ------------------------------------------------------------------------------------------
def check_blocks(s: dict) -> list[dict]:
    c, b, sc, src, cl, ev = s["check"], s["buyer"], s["scan"], s["source"], s["clocks"], s["events"]
    ok = c["share"] >= 0.8
    half = next((r for r in b["at_close"] if r["minutes"] == 30), None)
    out: list[dict] = [B.kpis([
        B.kpi("Visti nei prezzi", pct(c["share"], 1), f"{of_total(c['shown'], c['pumps'])} pump; criterio: 8 su 10", "good" if ok else "bad"),
        B.kpi("Soglie", f"{fmt_num(100 * c['jump_min'], 1)}% · {fmt_num(c['volume_min'])}×", "salto e volume: 99° percentile dei momenti qualsiasi"),
        B.kpi("Momenti qualsiasi", pct(c["moved_shown"], 2), "che superano entrambe le soglie"),
        B.kpi("In perdita a 30 min", pct(half["losing"]) if half else "n.d.", "chi compra alla chiusura del primo minuto", "bad"),
    ])]
    left = c["left_out"]
    out.append(B.text("Che cosa si verifica", [
        f"Se un annuncio è un pump, al minuto annunciato il prezzo deve saltare e il volume moltiplicarsi. La verifica riguarda i pump annunciati su Binance, "
        f"il solo exchange dell'archivio con prezzi al minuto pubblici: {fmt_num(c['binance'])} pump, di cui {fmt_num(c['futures'])} sui futures (esclusi), "
        f"{fmt_num(left.get('senza orologio', 0))} senza un orologio utilizzabile e {fmt_num(left.get('senza prezzi', 0))} senza prezzi. Restano "
        f"{fmt_num(c['pumps'])} pump.",
        f"Per ogni pump si misurano due numeri al minuto annunciato: la salita del prezzo nei cinque minuti che seguono, contro il prezzo di due minuti prima, "
        f"e il volume degli stessi cinque minuti contro quello solito della coppia nel giorno precedente. Il metro sono gli stessi due numeri, per la stessa "
        f"coppia, a {fmt_num(c['moved_times'])} momenti qualsiasi: il minuto annunciato spostato da {c['moved_hours'][0]} a {c['moved_hours'][1]} ore, prima e dopo. "
        f"Un pump è visto nei prezzi quando supera entrambi i 99° percentili di quei momenti: salto oltre {il_pct(c['jump_min'], 1)}, volume oltre "
        f"{fmt_num(c['volume_min'], 1)} volte il solito.",
        f"Criterio fissato nel piano: almeno 8 pump su 10. Risultato: {of_total(c['shown'], c['pumps'])}, {il_pct(c['share'], 1)}; tra i pump visti il salto mediano "
        f"è {il_pct(c['median_jump'], 1, 'di')} e il volume {fmt_num(c['median_volume'])} volte il solito. Il disegno della verifica è stato scritto prima di calcolarla "
        f"(tools/smwa3_build.py); la tabella di dove finiscono i pump non visti è stata aggiunta dopo.",
    ]))
    out.append(B.table("Per anno", [B.col("key", "Anno", "mono"), B.col("pumps", "Pump", "int"), B.col("shown", "Visti", "int"), B.col("share", "Quota", "bar", digits=0, max=100)],
                       [{"key": r["key"], "pumps": r["pumps"], "shown": r["shown"], "share": 100 * r["shown"] / r["pumps"]} for r in c["by_year"]], sortable=False))
    miss = c.get("misses") or {}
    label = {"entro dieci minuti": "il salto c'è, entro dieci minuti dal minuto annunciato: annuncio ripetuto in ritardo, o arrivato dopo",
             "a ore intere di distanza": "il salto c'è, a un numero intero di ore di distanza: per quell'annuncio l'orologio del gruppo è sbagliato",
             "altrove": "il salto c'è, in un altro momento delle dodici ore prima o dopo",
             "mai": "nessun salto nelle dodici ore prima e dopo: il volume sale, il prezzo quasi non si muove"}
    if miss:
        out.append(B.table("Il pump non visto" if c['pumps'] - c['shown'] == 1 else f"{cap(i_num(c['pumps'] - c['shown']))} pump non visti", [B.col("what", "Dove sono"), B.col("n", "Pump", "int")],
                           [{"what": label.get(k, k), "n": n} for k, n in sorted(miss.items(), key=lambda kv: -kv[1])], sortable=False))
    crowd = s["crowd"]["table"]
    out.append(B.table("Per numero di gruppi che lo annunciano", [
        B.col("groups", "Gruppi"), B.col("pumps", "Pump", "int"), B.col("shown", "Visti nei prezzi", "pct", digits=0),
        B.col("jump", "Salto mediano", "pct", digits=1), B.col("volume", "Volume mediano ×", "num", digits=0, hide_mobile=True)],
        [{"groups": r["groups"], "pumps": r["pumps"], "shown": None if r["shown"] is None else 100 * r["shown"],
          "jump": None if r["jump"] is None else 100 * r["jump"], "volume": r["volume"]} for r in crowd if r["pumps"]], sortable=False))

    def buyer_rows() -> list[dict]:
        late = {r["minutes"]: r for r in b["one_minute_late"]}
        rows = []
        for r in b["at_close"]:
            x = late.get(r["minutes"])
            rows.append({"after": "24 ore" if r["minutes"] == 1440 else times(r["minutes"], "minuto", "minuti"), "median": 100 * r["median"], "losing": 100 * r["losing"],
                         "q1": 100 * r["worst_quarter"], "q3": 100 * r["best_quarter"],
                         "late": None if not x else 100 * x["median"], "late_losing": None if not x else 100 * x["losing"]})
        return rows

    out.append(B.table(f"Che cosa ottiene chi compra ({fmt_num(b['pumps'])} pump visti nei prezzi)", [
        B.col("after", "Dopo"), B.col("median", "Rendimento mediano", "pct", digits=1), B.col("losing", "In perdita", "pct", digits=0),
        B.col("q1", "Quarto peggiore", "pct", digits=1, hide_mobile=True, help="un compratore su quattro fa peggio di così"),
        B.col("q3", "Quarto migliore", "pct", digits=1, hide_mobile=True, help="un compratore su quattro fa meglio di così"),
        B.col("late", "Un minuto dopo: mediano", "pct", digits=1, hide_mobile=True), B.col("late_losing", "in perdita", "pct", digits=0, hide_mobile=True)],
        buyer_rows(), sortable=False,
        note=f"Chi compra alla chiusura del minuto dell'annuncio, e chi compra un minuto più tardi. Il massimo arriva nel primo minuto nella metà dei casi "
             f"ed entro due minuti {il_pct(b['peak_within_2'], 0, 'in')}: salita mediana {il_pct(b['peak'], 1, 'di')} sul prezzo di prima dell'annuncio. Nell'ora prima "
             f"dell'annuncio il prezzo era già salito di almeno {il_pct(pumps.RUNUP_MIN)} {il_pct(b['runup_over'], 0, 'in')} dei pump, contro "
             f"{il_pct(b['moved_runup_over'])} dei momenti qualsiasi: una parte compra prima."
             + (f" Se un pump si vede nei prezzi lo si sa cinque minuti dopo l'acquisto: su tutti {i_num(b['all_30']['pumps'])} pump "
                f"controllati, compresi quelli che non si vedono, il rendimento mediano dopo 30 minuti è {signed(b['all_30']['median'])} e "
                f"{il_pct(b['all_30']['losing'])} è in perdita." if b.get("all_30") else "")))
    ch = sc["chosen"]
    cells = {(r["jump"], r["volume"]): r for r in sc["grid_before"]}
    later = {(r["jump"], r["volume"]): r for r in sc["grid_after"]}
    grid = []
    for key, r in cells.items():
        a = later.get(key) or {}
        mark = (r["jump"], r["volume"]) == (ch["jump"], ch["volume"])
        grid.append({"jump": 100 * r["jump"], "volume": r["volume"], "found": None if r["found"] is None else 100 * r["found"],
                     "false": None if r["false_rate"] is None else 100 * r["false_rate"],
                     "found_after": None if a.get("found") is None else 100 * a["found"], "false_after": None if a.get("false_rate") is None else 100 * a["false_rate"],
                     "chosen": {"label": "scelta", "tone": "good"} if mark else None, "_tone": "good" if mark else None})
    out.append(B.table("Trovare un pump senza conoscerne l'ora: le soglie provate", [
        B.col("jump", "Salto almeno", "pct", digits=0), B.col("volume", "Volume almeno ×", "num", digits=0),
        B.col("found", f"Trovati prima del {sc['split'][:4]}", "pct", digits=0), B.col("false", "Episodi ogni 100 giorni di controllo", "num", digits=1),
        B.col("found_after", "Trovati dopo", "pct", digits=0, hide_mobile=True), B.col("false_after", "Episodi ogni 100 giorni, dopo", "num", digits=1, hide_mobile=True),
        B.col("chosen", "", "badge")], grid, sortable=False,
        note=f"Il giorno di ogni pump e quattro giorni di controllo della stessa coppia (una, due, tre e quattro settimane prima) sono percorsi minuto per minuto "
             f"cercando i minuti che superano entrambe le soglie; un pump è trovato quando il minuto annunciato cade dentro un episodio, con dieci minuti di "
             f"margine. Regola di scelta, fissata prima: più pump trovati con al più {fmt_num(100 * sc['max_false'])} episodio ogni 100 giorni di controllo, sui "
             f"pump prima del {sc['split'][:4]} ({fmt_num(ch['before']['pumps'])} pump, {fmt_num(ch['before']['control_days'])} giorni di controllo); poi la "
             f"stessa coppia di soglie è letta sui pump successivi ({fmt_num(ch['after']['pumps'])} pump, {fmt_num(ch['after']['control_days'])} giorni). Dopo il "
             f"{sc['split'][:4]} gli episodi nei giorni di controllo sono {fmt_num(100 * ch['after']['false_rate'], 1)} ogni 100 giorni: "
             + ("il limite scelto prima non regge." if ch["after"]["false_rate"] > sc["max_false"] else "il limite scelto prima regge.")))
    hours = cl["hours"]
    ways = cl["rows_by_way"]
    out.append(B.text("Gli orologi dei gruppi", [
        f"L'orario dei messaggi nell'archivio non è UTC: è l'orologio di chi ha esportato il gruppo, avanti di un numero intero di ore. Per ogni annuncio su "
        f"Binance si cerca lo spostamento, tra −14 e +14 ore, al quale il volume della coppia è massimo; l'annuncio vota quando quel volume è almeno il doppio "
        f"del secondo e il prezzo sale almeno del 5% ({fmt_num(cl['clear_votes'])} voti su {fmt_num(cl['binance_rows'])} annunci). L'orologio di un gruppo in un "
        f"anno è l'ora votata da almeno quattro annunci su cinque, con almeno tre voti. Così {fmt_num(cl['groups_from_prices'])} gruppi hanno un orologio dai prezzi; "
        f"{fmt_num(cl['groups_from_shared'])} lo ricevono dagli annunci in comune con gruppi già collocati; {fmt_num(cl['groups_without'])} restano senza.",
        f"Con l'ora risultano {fmt_num(cl['rows_timed'])} annunci su {fmt_num(src['usable'])} ({fmt_num(ways.get('prezzi', 0))} dall'orologio del gruppo, "
        f"{fmt_num(ways.get('annunci in comune', 0))} dagli annunci in comune, {fmt_num(ways.get('stesso pump', 0))} perché coincidono a ore intere con un pump già "
        f"collocato): " + ", ".join(f"{fmt_num(n)} a UTC{int(h):+d}" for h, n in hours.items()) + f". Solo dopo la correzione gli annunci della stessa coppia entro dieci "
        f"minuti diventano un pump: {fmt_num(ev['all'])} pump, {fmt_num(ev['timed'])} con l'ora.",
        "Nella verifica l'ora di un annuncio non viene mai dai prezzi del suo stesso pump: l'orologio del gruppo è ricalcolato senza gli annunci della stessa "
        "coppia a meno di un giorno di distanza.",
    ]))
    bo = s.get("bounties") or {}
    if bo.get("pumped_tokens"):
        out.append(B.text("Campagne a pagamento", [
            f"Su BitcoinTalk, tra il {bo['first'][:4]} e il {bo['last'][:4]}, {fmt_num(bo['kept'])} campagne hanno pagato in token chi scriveva di un progetto "
            f"sui social o nel forum ({fmt_num(bo['names'])} nomi di token). {cap(i_num(bo['pumped_tokens'], 'di'))} token dei pump, {fmt_num(bo['pumped_with_campaign'])} "
            f"hanno almeno una campagna con lo stesso nome ({pct(bo['pumped_with_campaign'] / bo['pumped_tokens'])}); in {fmt_num(bo['campaign_before_pump'])} "
            f"la campagna comincia prima del primo pump.",
            "Il confronto è sul solo nome, e la stessa sigla indica spesso monete diverse: è un indizio da aprire dalla pagina del token, non una prova che "
            "promozione pagata e pump abbiano la stessa mano.",
        ]))
    out.append(B.text("Limiti", [
        f"L'archivio copre {fmt_num(src['groups'])} gruppi Telegram dal {src['first'][:4]} al {src['last'][:4]} e si ferma lì: un token assente non è per questo pulito, e "
        f"i gruppi di oggi non ci sono. Degli annunci sono usati solo gruppo, ora, exchange, coppia e nota degli autori: il testo dei messaggi non è mai letto.",
        "I prezzi al minuto ci sono solo per Binance. Per gli altri exchange l'archivio dice che una sigla è stata annunciata, non che cosa è successo al prezzo, "
        "né che la sigla sia la stessa moneta scambiata oggi altrove.",
        "Soglie e segni sono tarati su coppie piccole quotate in BTC tra il 2018 e il 2022. Sui token seguiti oggi, quasi tutti grandi e quotati in dollari, i "
        "falsi allarmi non sono gli stessi: un salto improvviso lì è raro e va letto per quello che è, un minuto anomalo, non la prova di una regia.",
        "L'elenco di circa 1 100 pump confermati citato nel piano non è stato usato: è pubblicato solo su GitHub, fuori da ciò che questo lavoro poteva leggere. "
        "Può essere aggiunto in seguito al registro, se il file viene fornito.",
        SOURCES,
    ]))
    return out


def archive_kpis(a: Archive, s: dict, followed: list[dict] | None) -> dict:
    ev = s["events"]
    ex = ev["by_exchange"]
    items = [B.kpi("Pump in archivio", fmt_num(ev["all"]), f"{s['source']['first'][:4]}-{s['source']['last'][:4]}, {fmt_num(s['source']['groups'])} gruppi Telegram"),
             B.kpi("Token colpiti", fmt_num(ev["tokens"]), f"{fmt_num(ev['repeated']['more'])} coppie più di una volta"),
             B.kpi("Su Binance", fmt_num(ex[0]["pumps"]) if ex and ex[0]["exchange"] == "binance" else "n.d.",
                   ", ".join(f"{exchange_name(x['exchange'])} {fmt_num(x['pumps'])}" for x in ex[1:3]))]
    if followed is not None:
        hit = [t["token"] for t in followed if a.by_token.get(t["token"])]
        items.append(B.kpi("Token seguiti", fmt_num(len(followed)), (", ".join(hit[:4]) + " in archivio") if hit else "nessuno in archivio", "warn" if hit else None))
    return B.kpis(items)


def picker(a: Archive, followed: list[dict]) -> dict[str, Any]:
    """Followed tokens first, then every token of the archive, the most pumped first."""
    seen = set()
    items = []
    for t in followed:
        n = len(a.by_token.get(t["token"], []))
        items.append({"id": t["token"], "label": t["token"], "sub": "seguito · " + (f"{fmt_num(n)} pump" if n else "nessun pump")})
        seen.add(t["token"])
    for k in a.tokens():
        if k not in seen:
            items.append({"id": k, "label": k, "sub": f"{fmt_num(len(a.by_token[k]))} pump"})
    first = next((t["token"] for t in followed if a.by_token.get(t["token"])), followed[0]["token"] if followed else None)
    return {"label": "Token", "placeholder": "Sigla del token (BNT, RDN, PEPE)", "prefix": "token-", "items": items, "default": first,
            "empty": "Nessun token con questa sigla nell'archivio. Per leggerne i prezzi va aggiunto tra i token seguiti."}
