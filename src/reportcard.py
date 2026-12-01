"""Free agency report card (rules: data/PREREGISTERED_reportcard.md). Standard library only, so it can run on a schedule.

  lock   : reportcard.py lock DATE NAME     freeze the picks, prices and lengths in data/plans (never overwrites)
  update : reportcard.py update [NAME]      fetch results -> data/reportcard/NAME.card.json and site/reportcard.json
"""
import csv
import datetime as dt
import hashlib
import html
import io
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "reportcard"
API = "https://statsapi.mlb.com/api/v1"
OPENING_DAY = "2027-03-25"
NUM = dict(zip("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen".split(), range(1, 16)))


def norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", re.sub(r"\b(jr|sr|ii|iii|iv)\b\.?", "", s))


def rows(name):
    with open(ROOT / "data" / name, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def get(url):
    for i in range(3):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return r.read()
        except Exception:
            if i == 2:
                raise
            time.sleep(5 * (i + 1))


def write(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1))
    os.replace(tmp, path)


# ---------------------------------------------------------------- news feed (rule 13)
FEED = "https://www.mlbtraderumors.com/feed"
CLUB = {"Diamondbacks": "AZ", "D-backs": "AZ", "Athletics": "ATH", "A's": "ATH", "Braves": "ATL", "Orioles": "BAL", "Red Sox": "BOS",
        "Cubs": "CHC", "White Sox": "CWS", "Reds": "CIN", "Guardians": "CLE", "Rockies": "COL", "Tigers": "DET", "Astros": "HOU",
        "Royals": "KC", "Angels": "LAA", "Dodgers": "LAD", "Marlins": "MIA", "Brewers": "MIL", "Twins": "MIN", "Mets": "NYM",
        "Yankees": "NYY", "Phillies": "PHI", "Pirates": "PIT", "Padres": "SD", "Giants": "SF", "Mariners": "SEA", "Cardinals": "STL",
        "Rays": "TB", "Rangers": "TEX", "Blue Jays": "TOR", "Nationals": "WSH"}
_T = "(" + "|".join(re.escape(c) for c in sorted(CLUB, key=len, reverse=True)) + ")"
MINOR = r" [Tt]o (?:A )?Minors?(?:[ -]League)? (?:Contract|Deal)"
PATTERNS = [("minor", rf"{_T} (?:To )?(?:Re-)?Sign (.+?){MINOR}"), ("signed", rf"{_T} (?:To )?(?:Re-)?Sign (.+)"),
            ("extended", rf"{_T}, (.+?) Agree To (?:[\w-]+ )?Extension"), ("extended", rf"{_T} Extend (.+)"),
            ("signed", rf"{_T}, (.+?) Agree To (?:[\w-]+ )?(?:Deal|Contract)"), ("traded", rf"{_T} (?:To )?Acquire (.+?)(?: From .+)?")]


def classify(title, names):
    """(kind, team, player key). Only an exact deal headline about ONE tracked player counts; otherwise it is just a mention."""
    t = title.replace("\u2019", "'").strip()
    for kind, pat in PATTERNS:
        m = re.fullmatch(pat, t)
        if m and norm(m[2]) in names:
            return kind, CLUB[m[1]], norm(m[2])
    hit = [n for n in names if n in norm(t)]
    return ("mention", None, hit[0]) if hit else None


def deal_in(title):
    """(kind, club, player name as written) for any exact deal headline, tracked player or not."""
    t = title.replace("\u2019", "'").strip()
    for kind, pat in PATTERNS:
        m = re.fullmatch(pat, t)
        if m and not re.search(r",| And | & |\d", m[2]):
            return kind, CLUB[m[1]], m[2].strip()
    return None


def terms_in(text):
    """(years, total $M) only when the post states exactly one clear deal; otherwise (None, None)."""
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or "")).replace("\xa0", " ")
    word = "|".join(NUM)
    found = {(NUM.get(a.lower()) or int(a), float(b)) for a, b in re.findall(
        rf"\b({word}|\d{{1,2}})-year,? (?:(?:deal|contract|extension|pact) (?:worth|for) )?(?:a guaranteed )?\$(\d+(?:\.\d+)?)MM\b",
        text, re.I)}
    if len(found) != 1:
        return None, None
    y, t = found.pop()
    return (y, t) if 1 <= y <= 15 and .7 <= t / y <= 80 else (None, None)


def merge_deals(*lists):
    """One entry per post; a later copy can fill in terms the first one did not have yet."""
    out = {}
    for d in [x for q in lists for x in q]:
        o = out.setdefault(d["link"], dict(d))
        if d.get("total") and not o.get("total"):
            o.update(years=d["years"], total=d["total"])
    return sorted(out.values(), key=lambda d: (d["time"], d["link"]))


def load(name):
    f = OUT / name
    return json.loads(f.read_text()) if f.exists() else []


def tracked(L, deals):
    """Deals about players in L, in the shape grade() expects."""
    names = {norm(v["name"]) for v in [*L["free_agents"].values(), *L["trades"].values()]}
    return [dict(d, player=norm(d["name"])) for d in deals if norm(d["name"]) in names]


def headlines(L):
    """Saved headlines plus new ones. The feed only holds the latest posts, so matches are kept. A failed feed changes nothing."""
    f = OUT / "headlines.json"
    H = json.loads(f.read_text()) if f.exists() else []
    names, seen = {norm(v["name"]) for v in [*L["free_agents"].values(), *L["trades"].values()]}, {h["link"] for h in H}
    try:
        items = ET.fromstring(urllib.request.urlopen(FEED, timeout=30).read()).findall(".//item")
        if not items:
            raise RuntimeError("empty feed")
    except Exception as e:
        print("   news feed unavailable this time:", type(e).__name__, e)      # one try per run: no retries, no workaround
        return H, False
    fresh = []
    for i in items:
        title, link = (i.findtext("title") or "").strip(), (i.findtext("link") or "").strip()
        if not link.startswith("https://www.mlbtraderumors.com/"):
            continue
        d = deal_in(title)
        if d:
            y, tot = terms_in(i.findtext("description")) if d[0] in ("signed", "extended") else (None, None)
            fresh.append(dict(link=link, title=title, time=parsedate_to_datetime(i.findtext("pubDate")).isoformat(),
                              kind=d[0], team=d[1], name=d[2], years=y, total=tot))
        c = classify(title, names)
        if c and link not in seen:
            H.append(dict(link=link, title=title, time=parsedate_to_datetime(i.findtext("pubDate")).isoformat(),
                          kind=c[0], team=c[1], player=c[2]))
            seen.add(link)
    old_deals = load("deals.json")
    deals = merge_deals(old_deals, fresh)
    if deals != old_deals:
        write(OUT / "deals.json", deals)
    H.sort(key=lambda h: h["time"])
    return H, True


# ---------------------------------------------------------------- lock
def lock(day, name):
    f = OUT / f"{name}.locked.json"
    OUT.mkdir(parents=True, exist_ok=True)
    if f.exists():
        sys.exit(f"{f} already exists; locked picks are never overwritten")
    P = {int(r["pid"]): r for r in rows("players.csv")}
    unsigned = {norm(n) for n in (ROOT / "data/unsigned_mlbcom.txt").read_text().replace("\n", ",").split(",") if n.strip()}
    length = {int(k): v for k, v in json.loads((ROOT / "data/lengths.json").read_text()).items()}
    num = lambda x: float(x) if x not in ("", "nan") else 0.0
    fa = {p: dict(name=r["name"], war=round(num(r["war"]), 1), price=round(num(r["price"]), 1), years=length.get(p), picks={})
          for p, r in P.items() if r["team"] == "FA" and num(r["war"]) >= .5 and r["proj_src"] == "model"
          and num(r["avail"]) > .6 and r["key"] in unsigned}
    trades = {}
    for g in sorted((ROOT / "data/plans").glob("*.json")):
        r = json.loads(g.read_text())
        for mode, p in r["plans"].items():
            for x in p["moves"]:
                if x["type"] == "sign":
                    fa[x["pid"]]["picks"].setdefault(r["team"], []).append(mode)
                else:
                    t = trades.setdefault(x["pid"], dict(name=x["name"], war=x["war"], frm=x["frm"], picks={}))
                    t["picks"].setdefault(r["team"], []).append(mode)
    deals = sorted(float(r["aav"]) for r in rows("price_sample.csv"))
    urls = {}
    for s in (ROOT / f"data/raw/contracts_{day}").glob("cots_*.html"):
        for u, t in re.findall(r'<a[^>]+href="(https://docs\.google\.com/spreadsheets/[^"]+)"[^>]*>(.*?)</a>',
                               s.read_text(errors="replace"), re.S):
            m = re.search(r"/d/(?!e/)([\w-]{20,})", u)
            if "27-31 payroll" in re.sub("<[^>]+>", "", t).lower() and m:
                gid = re.search(r"gid=(\d+)", u)
                urls[s.stem[5:]] = f"https://docs.google.com/spreadsheets/d/{m[1]}/export?format=csv" + (f"&gid={gid[1]}" if gid else "")
                break
    now = dt.datetime.now().astimezone()
    write(f, dict(name=name, data_day=day, locked_at=now.isoformat(timespec="seconds"), lock_date=now.date().isoformat(),
                  typical_price=round(deals[len(deals) // 2], 1),
                  free_agents={str(k): v for k, v in fa.items()}, trades={str(k): v for k, v in trades.items()}))
    (OUT / f"{name}.sha256").write_text(hashlib.sha256(f.read_bytes()).hexdigest())
    write(OUT / "cots_urls.json", urls)
    print(f"locked {name}: {len(fa)} free agents ({sum(bool(v['picks']) for v in fa.values())} picked), {len(trades)} trade targets, "
          f"typical price ${deals[len(deals) // 2]:.1f}M, {len(urls)} payroll sheets")


# ---------------------------------------------------------------- results
SLUG = {"AZ": "arizona-diamondbacks", "ATH": "athletics", "ATL": "atlanta-braves", "BAL": "baltimore-orioles", "BOS": "boston-red-sox",
        "CHC": "chicago-cubs", "CWS": "chicago-white-sox", "CIN": "cincinnati-reds", "CLE": "cleveland-guardians", "COL": "colorado-rockies",
        "DET": "detroit-tigers", "HOU": "houston-astros", "KC": "kansas-city-royals", "LAA": "los-angeles-angels", "LAD": "los-angeles-dodgers",
        "MIA": "miami-marlins", "MIL": "milwaukee-brewers", "MIN": "minnesota-twins", "NYM": "new-york-mets", "NYY": "new-york-yankees",
        "PHI": "philadelphia-phillies", "PIT": "pittsburgh-pirates", "SD": "san-diego-padres", "SF": "san-francisco-giants",
        "SEA": "seattle-mariners", "STL": "st-louis-cardinals", "TB": "tampa-bay-rays", "TEX": "texas-rangers", "TOR": "toronto-blue-jays",
        "WSH": "washington-nationals"}


def cots_terms(team, name, cache):
    """(years, total $M) from Cot's public payroll sheet, or None. One download per club per run."""
    urls = json.loads((OUT / "cots_urls.json").read_text())
    if team not in cache:
        try:
            time.sleep(2)
            cache[team] = get(urls[SLUG[team]]).decode("utf-8", "replace")
        except Exception as e:
            print("   Cot's sheet not available for", team, type(e).__name__)
            cache[team] = ""
    for r in csv.reader(io.StringIO(cache[team])):
        m = re.fullmatch(r"([^,\d$]{2,30}), ([^,\d$]{1,25})", r[0].strip("* ")) if r else None
        if m and norm(m[2].strip("* ") + m[1]) == norm(name) and len(r) > 10:
            t = re.match(r"(\d+) ?yr?s?/\$([\d.,]+)(M|K)?\s*\((\d\d)", r[10].strip())
            if t and t[4] == "27":
                v = float(t[2].replace(",", ""))
                return int(t[1]), v if t[3] == "M" else v / 1e3 if t[3] == "K" else v / 1e6
    return None


def feeds(L):
    """Official MLB data. Raises if anything looks incomplete, so the last good card is kept."""
    ab = {t["id"]: t["abbreviation"] for t in json.loads(get(f"{API}/teams?sportId=1&season=2026"))["teams"]}
    today = min(dt.date.today(), dt.date(2027, 4, 15))
    tx, a = [], dt.date.fromisoformat(L["lock_date"])
    while a <= today:
        b = min(a + dt.timedelta(days=27), today)
        tx += json.loads(get(f"{API}/transactions?startDate={a}&endDate={b}&sportId=1"))["transactions"]
        a = b + dt.timedelta(days=1)
    fa = json.loads(get(f"{API}/people/freeAgents?season=2026"))["freeAgents"]
    if len(ab) != 30 or len(fa) < 300:
        raise RuntimeError(f"incomplete MLB data (teams {len(ab)}, free agents {len(fa)})")
    return ab, tx, fa


def grade(L, old, H=(), prelock=True):
    ab, tx, feed = feeds(L)
    moves = {norm(r["player"]): r for r in rows("reported_moves.csv")}
    ext = {norm(r["player"]): r for r in rows("reported_extensions.csv")}
    early = {norm(r["player"]): r["team"] for r in rows("reportcard_prelock.csv")} if prelock else {}      # rule 10: never graded
    ign = ROOT / "data/headline_ignore.txt"
    ign = set(ign.read_text().split()) if ign.exists() else set()
    locked_at, fas = dt.datetime.fromisoformat(L["locked_at"]), {norm(v["name"]) for v in L["free_agents"].values()}
    home = {norm(v["name"]): v["frm"] for v in L["trades"].values()}
    for h in H:
        p, kind = h["player"], h["kind"]
        counts = p in fas and kind in ("signed", "minor") or p in home and (
            kind == "traded" and h["team"] != home[p] or kind == "extended" and h["team"] == home[p])
        if not counts or h["link"] in ign:
            continue
        if dt.datetime.fromisoformat(h["time"]) < locked_at:
            early.setdefault(p, h["team"])
        elif kind == "extended":
            ext.setdefault(p, dict(team=h["team"]))
        else:                                       # reported_moves.csv wins over a headline
            moves.setdefault(p, dict(team=h["team"], years=str(h.get("years") or ""), total=str(h.get("total") or ""), note="minor" if kind == "minor" else "", minor=kind == "minor"))
    by, cache, over = {}, {}, dt.date.today().isoformat() >= OPENING_DAY
    for t in tx:
        if "person" in t and t.get("typeCode") in ("SFA", "TR"):
            by.setdefault(str(t["person"]["id"]), []).append(t)
    feed = {str(x["player"]["id"]): x for x in feed}
    F, T = [], []
    for pid, v in L["free_agents"].items():
        r = dict(pid=pid, name=v["name"], war=v["war"], our_price=v["price"], our_years=v["years"], picks=v["picks"],
                 status="Available", team=None, years=None, total=None, source=None, date=None)
        s = [t for t in by.get(pid, []) if t["typeCode"] == "SFA" and t.get("toTeam", {}).get("id") in ab]
        major = [t for t in s if "minor league" not in t.get("description", "").lower()]
        rep = moves.get(norm(v["name"]))
        if norm(v["name"]) in early:
            r.update(status="Before lock", team=early[norm(v["name"])] or None, source="reported")
        elif major or s:
            t = (major or s)[0]
            r.update(team=ab[t["toTeam"]["id"]], date=t.get("date"), source="official", status="Signed" if major else "Minor-league deal")
            note = (feed.get(pid) or {}).get("notes", "").lower()
            m = re.search(r"\b(" + "|".join(NUM) + r"|\d+)[- ]year", note)
            if major and m and (feed[pid].get("newTeam") or {}).get("id") == t["toTeam"]["id"]:
                r["years"] = NUM.get(m[1]) or int(m[1])
        elif rep:
            off = rep["team"] == "OFF"
            r.update(team=None if off else rep["team"], source="reported",
                     status="Minor-league deal" if rep.get("minor") else "Signed" if not off else "Minor-league deal" if "minor" in rep["note"].lower() else "Left MLB")
        elif over:
            r["status"] = "Unsigned"
        if r["status"] == "Signed":
            if rep and rep["team"] == r["team"]:
                r["years"] = r["years"] or (int(float(rep["years"])) if rep["years"] else None)
                r["total"] = float(rep["total"]) if rep["total"] else None
            was = old.get(pid, {})
            if r["total"] is None and was.get("team") == r["team"] and was.get("total"):
                r["years"], r["total"] = was["years"], was["total"]
            if r["total"] is None and r["source"] == "official":
                c = cots_terms(r["team"], v["name"], cache)
                if c:
                    r["years"], r["total"] = c
            if v["picks"]:
                r["team_grade"] = "Match" if r["team"] in v["picks"] else "Different team"
            if r["total"] and r["years"]:
                real = r["total"] / r["years"]
                r["real_price"] = round(real, 1)
                r["price_grade"] = "Hit" if abs(real - v["price"]) <= max(3.0, .2 * real) else "Too high" if v["price"] > real else "Too low"
            if r["years"] and v["years"]:
                d = v["years"] - r["years"]
                r["years_grade"] = "Hit" if d == 0 else "Close" if abs(d) == 1 else "Too long" if d > 0 else "Too short"
        F.append(r)
    for pid, v in L["trades"].items():
        r = dict(pid=pid, name=v["name"], war=v["war"], frm=v["frm"], picks=v["picks"], status="Not traded" if over else "Waiting",
                 team=None, source=None, date=None)
        s = [t for t in by.get(pid, []) if t["typeCode"] == "TR" and t.get("toTeam", {}).get("id") in ab and ab[t["toTeam"]["id"]] != v["frm"]]
        rep, e = moves.get(norm(v["name"])), ext.get(norm(v["name"]))
        if norm(v["name"]) in early:
            r.update(status="Before lock", team=early[norm(v["name"])] or None, source="reported")
        elif s:
            r.update(team=ab[s[0]["toTeam"]["id"]], date=s[0].get("date"), source="official")
        elif rep and rep["team"] not in ("OFF", v["frm"]):
            r.update(team=rep["team"], source="reported")
        elif e and e["team"] == v["frm"]:
            r.update(status="Extended", source="reported")
        if r["team"] and r["status"] != "Before lock":
            r["status"] = r["team_grade"] = "Match" if r["team"] in v["picks"] else "Traded elsewhere"
        T.append(r)
    return F, T


def summary(L, F, T):
    avg = lambda x: round(sum(x) / len(x), 2) if x else None
    team = [r for r in F if r.get("team_grade")]
    pr = [r for r in F if r.get("price_grade")]
    yr = [r for r in F if r.get("years_grade")]
    tr = [r for r in T if r.get("team_grade")]
    chance = lambda x: round(sum(len(r["picks"]) / 30 for r in x), 1)
    return dict(
        team=dict(n=len(team), matches=sum(r["team_grade"] == "Match" for r in team), chance=chance(team),
                  waiting=sum(bool(r["picks"]) and r["status"] == "Available" for r in F)),
        price=dict(n=len(pr), hits=sum(r["price_grade"] == "Hit" for r in pr), miss=avg([abs(r["real_price"] - r["our_price"]) for r in pr]),
                   baseline=avg([abs(r["real_price"] - L["typical_price"]) for r in pr])),
        years=dict(n=len(yr), hits=sum(r["years_grade"] == "Hit" for r in yr), close=sum(r["years_grade"] == "Close" for r in yr),
                   miss=avg([abs(r["years"] - r["our_years"]) for r in yr]), baseline=avg([abs(r["years"] - 1) for r in yr])),
        trades=dict(n=len(tr), matches=sum(r["team_grade"] == "Match" for r in tr), chance=chance(tr),
                    extended=sum(r["status"] == "Extended" for r in T), waiting=sum(r["status"] == "Waiting" for r in T)))


def update(name=None, quiet=False):
    f = OUT / f"{name}.locked.json" if name else sorted(OUT.glob("*.locked.json"), key=lambda p: p.stat().st_mtime)[-1]
    name = f.name.replace(".locked.json", "")
    if hashlib.sha256(f.read_bytes()).hexdigest() != (OUT / f"{name}.sha256").read_text().strip():
        sys.exit(f"{f.name} was changed after it was locked; stopping")
    L, c = json.loads(f.read_text()), OUT / f"{name}.card.json"
    prev = json.loads(c.read_text()) if c.exists() else {}
    old = {r["pid"]: r for r in prev.get("free_agents", []) + prev.get("trades", [])}
    H, feed_ok = headlines(L)
    deals = load("deals.json")
    strict = tracked(L, deals)
    links = {d["link"] for d in strict}
    try:
        F, T = grade(L, old, strict + [h for h in H if h["link"] not in links])
    except Exception as e:
        sys.exit(f"update failed ({type(e).__name__}: {e}); the last good card was kept")
    now, news = dt.datetime.now().astimezone().isoformat(timespec="seconds"), []
    if prev:
        for r in F + T:
            o = old.get(r["pid"], {})
            if any(o.get(k) != r.get(k) for k in ("status", "team", "years", "total", "source")):
                news.append(dict(time=now, name=r["name"], before=" ".join(filter(None, [o.get("status"), o.get("team")])),
                                 after=" ".join(filter(None, [r["status"], r["team"]])), source=r["source"]))
    card = dict(name=name, locked_at=L["locked_at"], updated=now, typical_price=L["typical_price"], summary=summary(L, F, T),
                free_agents=F, trades=T, log=(news + prev.get("log", []))[:200],
                news_checked=now if feed_ok else prev.get("news_checked"), news=list(reversed(H))[:12])
    if feed_ok and H:
        write(OUT / "headlines.json", H)
    write(c, card)
    if not quiet:
        write(ROOT / "site" / "reportcard.json", card)
        status(deals)
    print(now, name, json.dumps(card["summary"]))
    for n in news:
        print("   NEW:", n["name"], "|", n["before"], "->", n["after"], f"({n['source']})")
    return news


def watch(day):
    """Remember the players in the NEWEST plans so the site can switch off moves that can't happen. Never graded; replaced each rebuild."""
    fa, trades = {}, {}
    for g in sorted((ROOT / "data/plans").glob("*.json")):
        r = json.loads(g.read_text())
        for mode, p in r["plans"].items():
            for x in p["moves"]:
                v = dict(name=x["name"], war=x["war"], picks={})
                v = fa.setdefault(str(x["pid"]), dict(v, price=x["aav"], years=x["years"])) if x["type"] == "sign" \
                    else trades.setdefault(str(x["pid"]), dict(v, frm=x["frm"]))
                v["picks"].setdefault(r["team"], []).append(mode)
    now = dt.datetime.now().astimezone()
    write(OUT / "current.watch.json", dict(name="current", data_day=day, locked_at="2026-11-01T00:00:00-04:00",
                                           lock_date=(now.date() - dt.timedelta(days=1)).isoformat(), built=now.isoformat(timespec="seconds"),
                                           typical_price=0, free_agents=fa, trades=trades))
    print(f"watching the newest plans: {len(fa)} free agents, {len(trades)} trade targets")


def status(deals):
    """site/status.json for the newest plans. On any failure the last good file stays."""
    f = OUT / "current.watch.json"
    if not f.exists():
        return
    W, s = json.loads(f.read_text()), ROOT / "site" / "status.json"
    old = json.loads(s.read_text()) if s.exists() else {}
    prev = {r["pid"]: r for r in old.get("free_agents", []) + old.get("trades", [])} if old.get("built") == W["built"] else {}
    try:
        F, T = grade(W, prev, tracked(W, deals), prelock=False)
    except Exception as e:
        print("   could not check the newest plans:", type(e).__name__, e)
        return
    keep = ("pid", "name", "status", "team", "source")
    out = dict(built=W["built"], updated=dt.datetime.now().astimezone().isoformat(timespec="seconds"),
               free_agents=[{k: r.get(k) for k in keep} for r in F], trades=[{k: r.get(k) for k in keep} for r in T])
    write(s, out)
    gone = [r["name"] for r in F + T if r["status"] not in ("Available", "Waiting")]
    print("   newest plans: no longer available:", gone or "none")


def notify(news):
    msg = (", ".join(f"{n['name']}: {n['after']}" for n in news[:3]) + (f" and {len(news) - 3} more" if len(news) > 3 else "")) \
        .replace("\\", "").replace('"', "'")
    subprocess.run(["/usr/bin/osascript", "-e", f'display notification "{msg}" with title "MLB report card updated"'], check=False)


if __name__ == "__main__":
    if sys.argv[1] == "lock":
        lock(sys.argv[2], sys.argv[3])
    elif sys.argv[1] == "watch":
        watch(sys.argv[2])
    else:
        args = [a for a in sys.argv[2:] if not a.startswith("--")]
        n = update(args[0] if args else None, quiet="--test" in sys.argv)
        if n and "--notify" in sys.argv:
            notify(n)
