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
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "reportcard"
API = "https://statsapi.mlb.com/api/v1"
OPENING_DAY = "2027-03-25"
NUM = dict(zip("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen".split(), range(1, 16)))


def norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", re.sub(r"\b(jr|sr|ii|iii|iv)\b\.?", "", s))


def rows(name):
    if not (ROOT / "data" / name).exists():
        return []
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
CLUB = {"Diamondbacks": "AZ", "D-backs": "AZ", "D-Backs": "AZ", "Athletics": "ATH", "A's": "ATH", "Braves": "ATL", "Orioles": "BAL", "Red Sox": "BOS",
        "Cubs": "CHC", "White Sox": "CWS", "Reds": "CIN", "Guardians": "CLE", "Rockies": "COL", "Tigers": "DET", "Astros": "HOU",
        "Royals": "KC", "Angels": "LAA", "Dodgers": "LAD", "Marlins": "MIA", "Brewers": "MIL", "Twins": "MIN", "Mets": "NYM",
        "Yankees": "NYY", "Phillies": "PHI", "Pirates": "PIT", "Padres": "SD", "Giants": "SF", "Mariners": "SEA", "Cardinals": "STL",
        "Rays": "TB", "Rangers": "TEX", "Blue Jays": "TOR", "Nationals": "WSH"}
_T = "(" + "|".join(re.escape(c) for c in sorted(CLUB, key=len, reverse=True)) + ")"
END = r"(?:To|On) (?:A )?Minors?(?:[ -]League)? (?:Contract|Deal)s?"
_C, _TO, _FRM = (f"(?P<{g}>{_T[1:]}" for g in ("club", "to", "frm"))
PATTERNS = [("minor", rf"{_C} (?:To )?(?:(?:Re-)?Sign|Add) (?P<who>.+?) {END}"),
            ("minor", rf"{_C}, (?P<who>.+?) (?:Agree To|Sign) (?:A )?Minor[ -]League (?:Deal|Contract)s?"),
            ("minor", rf"{_C} Agree To (?:A )?Minor[ -]League Deals? With (?P<who>.+)"),
            ("extended", rf"{_C} (?:To )?Sign (?P<who>.+?) To (?:[\w-]+ )?(?:Contract )?Extension"),
            ("extended", rf"{_C}, (?P<who>.+?) Agree To (?:[\w-]+ )?Extension"), ("extended", rf"{_C} (?:To )?Extend (?P<who>.+)"),
            ("signed", rf"{_C} (?:To )?(?:Re-)?Sign (?P<who>.+?)(?: To (?:[\w-]+ ){{0,2}}(?:Deal|Contract))?"),
            ("signed", rf"{_C}, (?P<who>.+?) (?:Agree To|Sign) (?:[\w-]+ ){{0,2}}(?:Deal|Contract)"),
            ("signed", rf"(?P<who>.+?) (?:To )?Accepts? Qualifying Offer From (?:The )?{_C}"),
            ("abroad", r"(?P<who>.+?) (?:Re-)?Signs? With (?:KBO|NPB)'s .+"), ("abroad", r"(?:KBO|NPB)'s .+? (?:Re-)?Sign (?P<who>.+)"),
            ("swap", rf"{_C}, {_TO} (?:To )?Swap (?P<who>.+?)(?: For |, )(?P<back>.+?)(?: In .+)?"),
            ("traded", rf"{_FRM} (?:To )?Trade (?P<who>.+?) To (?:The )?{_TO}(?: For (?P<back>.+))?"),
            ("traded", rf"{_C} (?:To )?(?:Re-?)?[Aa]cquire (?P<who>.+?)(?: From (?:The )?{_FRM}(?: For (?P<back>.+))?)?")]
NAME = re.compile(r"[^\W\d_][\w.'-]*(?: [^\W\d_][\w.'-]*){1,3}")
NOT_NAME = re.compile(r"(?:To|For|From|After|As|On|In|With|Two|Three|Four|Five|Several|Others?|Reliever|Pitcher|Catcher|Designate|DFA|Release|Place|Option|"
                      r"Outright|Claim|Trade|Sign|Select|Recall|Add|Activate|Move|Transfer|Waive|Non-Tender|Announce|Acquire|Extend|Promote|Hire|Finalize)", re.I)
# a deal that did not happen: present-tense headline, no hedging, and it must name exactly one player with a reported deal
OFF = re.compile(r"\b(?:falls? (?:through|apart)|called off|nix(?:ed|es)|backed out of|voided|will not be completed|won't be completed)\b", re.I)
HEDGE = re.compile(r"\b(?:could|may|might|if|after|following|nearly|almost|unlikely|not|fears?|risk)\b|\?", re.I)


# Labor news that could change the rules the plans use. It alerts someone and adds a note to the site; it never changes a rule.
LABOR = re.compile(r"\b(?:CBA|Collective Bargaining|Lockout|Luxury Tax|Competitive Balance Tax|Salary Cap|Lock(?:s|ed)? Out)\b", re.I)
HAPPENED = re.compile(r"\b(?:agree(?:s|d|ment)?|reach(?:es|ed)?|ratif\w+|announce\w*|begins?|begun|institut\w+|implement\w*|lift(?:s|ed)?|ends?|ended|"
                      r"approve\w*|tentative|locks out|locked out)\b", re.I)
GUESS = re.compile(r"\b(?:could|may|might|if|possib\w+|potential|likely|unlikely|expected|prepar\w+|propos\w+|rejects?|until|before|pre-lockout|"
                   r"how|what|poll|opener|podcast|notes|latest|talks|closer|not|no|without|far|hopes?|fears?)\b|\?", re.I)


def labor_news(title):
    return bool(LABOR.search(title) and HAPPENED.search(title) and not GUESS.search(title))


# Looks like a deal but the rules above can't read it: someone is told, and nothing is changed
DEALISH = re.compile(r"\b(?:Re-?Signs?|Signs?|Signing|Acquires?|Acquiring|Trades?|Traded|Trading|Extends?|Extension|Agrees?|Agreement|Deals?|Contract|"
                     r"Lands?|Swaps?|Sends?|Reunite|Retires?|Retirement|Qualifying Offer|Voided|Falls? Through|Called Off)\b")
NOISE = re.compile(r"\b(?:Interest(?:ed)?|Rumors|Notes|Expected|Could|Discuss\w*|Outright|Designate|Talks|Chat|Poll|Open To|Candidates?|Seeking|Looking|Fits?|"
                   r"Prefer|Unlikely|Willing|Explor\w+|Offered|Opener|Podcast|Coaching|Option|Plan\w*|Finalist|Wins?|Won't|Not|May|Might|Review|Latest|"
                   r"Offer(?:ed)?|Declined?|Close To|Nearing|Considering|Hoping|Reportedly Only|Market|Landing Spots|Grades?|Arbitration|Remaining|Top)\b|\?", re.I)


def plain(body):
    return html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"</(?:p|h\d|li)>|<br ?/?>", "\n", body or ""))).replace("\u2019", "'").replace("\xa0", " ")


def grp(kind):
    return "signed" if kind in ("minor", "abroad") else kind


def deals_in(title, body="", teams=None):
    """Every (kind, club, player, old club or None) in an exact deal headline. One unclear name drops only that name; other wording drops all.
    "A, B Swap X For Y" does not say who went where, so it needs teams ({player key: [clubs]}, from before the trade)."""
    t = title.replace("\u2019", "'").strip()
    for kind, pat in PATTERNS:
        m = re.fullmatch(pat, t)
        if not m:
            continue
        g, out = m.groupdict(), []
        club, to, frm = (CLUB.get(g.get(k)) for k in ("club", "to", "frm"))
        if kind == "swap":
            for side in (g["who"], g["back"]):
                at = (teams or {}).get(norm(side), [])
                if len(at) == 1 and at[0] in (club, to):
                    out.append(("traded", to if at[0] == club else club, side.strip(), at[0]))
            return out if len({d[1] for d in out}) == 2 else []
        to = "OFF" if kind == "abroad" else to or club
        parts = [x.strip() for x in re.split(r",\s*(?:and |& )?| [Aa]nd | & ", g["who"]) if x.strip()]
        if to == frm or any(NOT_NAME.fullmatch(w) for x in parts for w in x.split()):
            return []
        sides = [(x, to, frm) for x in parts]
        if kind == "traded" and g.get("back") and frm:
            back = [x.strip() for x in re.split(r",\s*(?:and |& )?| [Aa]nd | & ", g["back"]) if x.strip()]
            sides += [(x, frm, to) for x in back if not any(NOT_NAME.fullmatch(w) for w in x.split())]
        for x, to, frm in sides:
            if " " not in x:                                  # a last name only: the post's first mention gives the full name
                full = re.search(rf"\b((?:[A-Z]\.[A-Z]\.|[A-Z][\w'-]+) {re.escape(x)}(?: Jr\.)?)(?!\w)", plain(body))
                if not full:
                    continue
                x = full[1]
            if NAME.fullmatch(x) and x[0].isupper():
                out.append((kind, to, x, frm))
        return out
    return []


# The opening of a trade story names everyone in the deal. Only players now on one of the two clubs count (rule 18).
GO = re.compile(r"\b(?:acquir\w+|acquisition|trad(?:e|es|ed|ing)|swap|exchange|sen(?:t|d|ds|ding)|head(?:s|ed|ing)|going|receives?|gets?|in return|adds)\b", re.I)
NO = re.compile(r"\b(?:designat\w+|claim\w*|sign(?:s|ed|ing)?|select\w*|outright\w*|releas\w+|free agen\w+|originally|previously|"
                r"last (?:year|season|winter)|brother|joins?|optioned|roster|talks|discuss\w+|interest\w*)\b", re.I)


# after the first sentence, only wording that plainly says what came back
BACK = re.compile(r"\b(?:in return|as the return|in exchange|head(?:s|ed|ing)? (?:back )?to|(?:will )?receives?|also (?:adds?|gets?|acquires?))\b", re.I)


def others_in_trade(body, clubs, teams):
    t = re.sub(r"\b\d{1,2}:\d\d ?[ap]m(?: CT| CDT| CST)?:", " ", plain(body)).strip()
    out = {}
    for i_, x in enumerate([x for x in re.split(r"(?<=[\w)]\.)\s+(?=[A-Z])|\n+", t) if x and x.strip()][:2]):
        if not (GO if i_ == 0 else BACK).search(x) or NO.search(x):
            continue
        x = re.split(r"\b(?:as a|who|which|while|behind|alongside|to pair with|backup to)\b", x)[0]      # what follows is background, not the deal
        for n in re.findall(r"(?:[A-Z]\.[A-Z]\.|[A-Z][\w'-]+)(?: (?:[A-Z]\.|[A-Z][\w'-]+)){1,2}", x):
            w = n.split()
            for i in range(len(w)):
                for j in range(i + 2, len(w) + 1):
                    at = teams.get(norm(" ".join(w[i:j])), [])
                    if len(at) == 1 and at[0] in clubs:
                        out[norm(" ".join(w[i:j]))] = (" ".join(w[i:j]), at[0])
    return out


# ---------------------------------------------------------------- ESPN's transaction list (rule 18)
ESPN = "https://site.api.espn.com/apis/site/v2/sports/baseball/mlb/transactions?limit=100"
PLACE = {"Arizona": "AZ", "Atlanta": "ATL", "Baltimore": "BAL", "Boston": "BOS", "Cincinnati": "CIN", "Cleveland": "CLE", "Colorado": "COL",
         "Detroit": "DET", "Houston": "HOU", "Kansas City": "KC", "Miami": "MIA", "Milwaukee": "MIL", "Minnesota": "MIN", "Philadelphia": "PHI",
         "Pittsburgh": "PIT", "San Diego": "SD", "San Francisco": "SF", "Seattle": "SEA", "St. Louis": "STL", "Tampa Bay": "TB", "Texas": "TEX",
         "Toronto": "TOR", "Washington": "WSH"}
_POS = r"(?:RHP|LHP|SP|RP|P|C|1B|2B|3B|SS|INF|IF|OF|LF|CF|RF|DH|UT|UTL|UTIL)s?"
_VERB = (r"(?:Agreed|Acquired|Traded|Signed|Designated|Claimed|Claimer|Released|Reinstated|Sent|Selected|Placed|Named|Assigned|Waived|Outrighted|"
         r"Non-tendered|Recalled|Optioned|Re-signed|Activated|Declined|Exercised|Purchased|Transferred|Announced)")


def espn_names(s):
    out = []
    for x in re.split(r",\s*(?:and )?| and ", s):
        if re.search(r"(?<![A-Z])(?<!\bJr)(?<!\bSr)\. ", x):              # two sentences ran together
            return out
        x = re.sub(rf"^(?:{_POS} )+", "", x.strip().rstrip("."))
        x += "." if re.search(r" (?:Jr|Sr)$", x) else ""
        if NAME.fullmatch(x) and x[0].isupper() and not re.search(r"cash|player to be|consideration", x, re.I):
            out.append(x)
    return out


def espn_deals(team, text):
    """(kind, club, player, old club) for each signing and for both sides of each trade in one ESPN entry."""
    out = []
    for s in re.split(rf"\.\s+(?={_VERB}\b|[A-Z][a-z]+ed\b)", text.strip()):      # ESPN has typos such as "Recallled"
        m = re.fullmatch(r"(?:Agreed to terms with|Signed|Re-signed) (.+?)(?: (?:on|to) (.+?))?\.?", s.strip())
        if m:
            q = m[2] or ""
            out += [("minor" if "minor" in q else "extended" if "extension" in q else "signed", team, n, None) for n in espn_names(m[1])]
            continue
        m = re.fullmatch(r"(Acquired|Traded) (.+?) (?:from|to) (?:the )?([A-Z][\w. ]+?) (?:in exchange )?for (.+?)\.?", s.strip())
        if m:
            o = next((c for n, c in CLUB.items() if m[3].endswith(n)), PLACE.get(m[3].strip()))
            if o and o != team:
                a, b = espn_names(m[2]), espn_names(m[4])
                a, b = (b, a) if m[1] == "Traded" else (a, b)
                out += [("traded", team, n, o) for n in a] + [("traded", o, n, team) for n in b]
    return out


def espn(old, teams):
    """ESPN entries about players in our data. One try. An entry ESPN removed is dropped; if ESPN fails, the saved ones stay."""
    mine = [d for d in old if d.get("src") == "ESPN"]
    if not teams:
        return mine
    try:
        tx = json.loads(urllib.request.urlopen(ESPN, timeout=30).read())["transactions"]
        if len(tx) < 20:
            raise RuntimeError(f"only {len(tx)} entries")
        days = sorted(t["date"][:10] for t in tx)
        now, have, seen, out = dt.datetime.now(dt.timezone.utc), {d["link"]: d for d in mine}, set(), []
        for t in tx:
            day, club = t["date"][:10], {"ARI": "AZ", "CHW": "CWS"}.get(t["team"]["abbreviation"], t["team"]["abbreviation"])
            if day < "2026-11-27" or club not in CLUB.values():
                continue
            for kind, to, name, frm in espn_deals(club, t["description"]):
                k, link = norm(name), f"espn:{day}:{kind}:{to}:{norm(name)}"
                if link in seen:
                    continue
                seen.add(link)
                at = teams.get(k, [])
                # plain "agreed to terms" can be an arbitration deal, so a signing must be about a free agent; a trade must match his club
                fits = "FA" in at if grp(kind) == "signed" else at == [frm] if kind == "traded" else at == [to]
                if link in have or fits:
                    late = dt.datetime.fromisoformat(day + "T23:59:59").replace(tzinfo=ZoneInfo("America/New_York"))      # only a date is given
                    when = min(now, late).isoformat(timespec="seconds")
                    out.append(have.get(link) or dict(link=link, title=f"ESPN: {t['description'][:140]}", time=when, updated=when, noted=when, date=day, src="ESPN",
                                                      kind=kind, team=to, frm=frm, name=name, years=None, total=None))
        return out + [d for d in mine if d["date"] <= days[0] and d["link"] not in seen]      # older than this page: keep
    except Exception as e:
        print("   ESPN's list unavailable this time:", type(e).__name__, e)
        return mine


def deal_in(title):
    """(kind, club, player name as written) when the headline is about exactly one player."""
    d = deals_in(title)
    return d[0][:3] if len(d) == 1 else None


def called_off(title, names):
    """(group, player key) when a headline says one known deal is off."""
    t = title.replace("\u2019", "'")
    hit = [n for n in names if n in norm(t)]
    if not OFF.search(t) or HEDGE.search(re.sub("won't be|will not be", "", t, flags=re.I)) or len(hit) != 1:
        return None
    return ("traded" if re.search(r"\btrade", t, re.I) else "extended" if re.search(r"extension", t, re.I) else "signed"), hit[0]


def classify(title, names):
    """(kind, team, player key). Only an exact deal headline about ONE tracked player counts; otherwise it is just a mention."""
    d = [x for x in deals_in(title) if norm(x[2]) in names]
    if len(d) == 1:
        return d[0][0], d[0][1], norm(d[0][2])
    hit = [n for n in names if n in norm(title)]
    return ("mention", None, hit[0]) if hit else None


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


# a contract from the past, not this deal
PAST = re.compile(r"\b(?:last (?:winter|offseason|year|season|spring|summer|november|december|january|february)|previous(?:ly)?|prior|originally|ago|"
                  r"back in|(?:in|after|before|during|since) (?:the )?20[012]\d|20[012]\d-\d\d|earlier|had (?:signed|agreed|inked))\b", re.I)


def own_terms(text, body, who, teams):
    """terms_in(), using only sentences that name no other player and aren't about an earlier deal (rule 19).
    The Laureano post gave only Varsho's price, and it was saved as Laureano's."""
    me, last = norm(who), lambda n: re.sub(r" (?:Jr\.|Sr\.|II|III)$", "", n).split()[-1]
    linked = [plain(x).strip() for x in re.findall(r"<strong>\s*<a [^>]*baseball-reference[^>]*>(.*?)</a>", body or "", re.S)]
    surnames, keep = {last(n) for n in linked if n and norm(n) != me} - {last(who)}, []
    for x in re.split(r"(?<!Jr\.)(?<!St\.)(?<=[\w)%]\.)\s+(?=[A-Z])|\n+", plain(text)):
        n = norm(x)
        if not (PAST.search(x) or any(re.search(rf"\b{re.escape(w)}\b", x) for w in surnames)
                or any(len(k) > 7 and k in n and k not in me and me not in k for k in teams)):
            keep.append(x)
    return terms_in("\n".join(keep))


MINOR = re.compile(r"\bminor[ -]league (?:deals?|contracts?|agreements?|pacts?)\b|\b(?:deals?|contracts?) (?:to|on|with) (?:a )?minors?\b", re.I)
MAJOR = re.compile(r"\b(?:major|big)[ -]league (?:deals?|contracts?|agreements?|pacts?)\b|\$\d", re.I)


def level(body):
    """"minor" or "major" when a story's first sentence says so, else None (rule 20). "Pirates To Sign Yohel Pozo" was a minor-league deal."""
    t = re.sub(r"^(?:(?:today|(?:jan|feb|mar|apr|may|june?|july?|aug|sept?|oct|nov|dec)[a-z]*\.? \d+)(?:, \d+:\d\d ?[ap]m)?|\d+:\d\d ?[ap]m)"
               r"(?: C[DS]?T)?: *", "", plain(body).strip(), flags=re.I)
    x = re.split(r"(?<!Jr\.)(?<!St\.)(?<=[\w)%]\.)\s+(?=[A-Z])|\n+", t)[0]
    return "major" if MAJOR.search(x) else "minor" if MINOR.search(x) and not PAST.search(x) else None


SPLIT_YR = re.compile(r"\b(" + "|".join(NUM) + r"|\d{1,2})-year\b(?=[^.]{0,40}\b(?:deal|contract|pact|agreement|extension)\b)", re.I)
SPLIT_MONEY = re.compile(r"\$(\d+(?:\.\d+)?)MM\b")
SPLIT_PAY = re.compile(r"\b(?:guarantee[ds]?|worth|salary|earn|earns|will be paid|will make|valued at|for)\b",re.I)
SPLIT_SIDE = re.compile(r"\b(?:bonus(?:es)?|incentives?|options?|buyout|posting fee|escalators?|opt-outs?|could (?:make|earn) (?:an )?additional|up to|max(?:imum)?)\b",re.I)
SPLIT_DATE = r"(?:(?:today|(?:jan|feb|mar|apr|may|june?|july?|aug|sept?|oct|nov|dec)[a-z]*\.? \d+)(?:, \d+:\d\d ?[ap]m)?|\d+:\d\d ?[ap]m)(?: C[DS]?T)?:"
def first_par(body):
    paras=[p.strip() for p in re.split(r"</p>|\n\s*\n",body or "") if plain(p).strip()]
    return plain(paras[0]).strip() if paras else ""
def split_terms(body, who, teams):
    """(years, total) from terms split across sentences of the first paragraph (rule 21). Fairbanks: "one-year contract ... $4MM guarantee"."""
    p=re.sub(r"^"+SPLIT_DATE+r" *","",first_par(body),flags=re.I)
    me=norm(who); last=lambda n: re.sub(r" (?:Jr\.|Sr\.|II|III)$","",n).split()[-1]
    linked=[plain(x).strip() for x in re.findall(r"<strong>\s*<a [^>]*baseball-reference[^>]*>(.*?)</a>",body or "",re.S)]
    sur={last(n) for n in linked if n and norm(n)!=me}-{last(who)}
    keep=[]
    for x in re.split(r"(?<!Jr\.)(?<!St\.)(?<=[\w)%]\.)\s+(?=[A-Z])",p):
        n=norm(x)
        if PAST.search(x) or any(re.search(rf"\b{re.escape(w)}\b",x) for w in sur) or any(len(k)>7 and k in n and k not in me and me not in k for k in teams): continue
        keep.append(x)
    ys={(NUM.get(m.lower()) or int(m)) for x in keep for m in SPLIT_YR.findall(x)}
    ms={float(m) for x in keep if SPLIT_PAY.search(x) and not SPLIT_SIDE.search(x) for m in SPLIT_MONEY.findall(x)}
    if len(ys)!=1 or len(ms)!=1: return None,None
    y,t=ys.pop(),ms.pop()
    return (y,t) if 1<=y<=15 and .7<=t/y<=80 else (None,None)


def unreverse(d, prev):
    """(kind, club, player, old club), using the earliest saved direction if this reading sends the player the opposite way (rule 22)."""
    kind, club, who, frm = d
    for x in sorted(prev, key=lambda x: x.get("noted", "")):
        if kind == "traded" and x["kind"] == "traded" and norm(x["name"]) == norm(who):
            return (kind, x["team"], who, x["frm"]) if (x["team"], x["frm"]) == (frm, club) else d
    return d


def merge_deals(*lists):
    """Newest version of each post wins, so a corrected headline replaces the old one. The first post time is kept (rule 10)."""
    posts = {}
    for q in lists:
        new = {}
        for d in q:
            new.setdefault(d["link"], []).append(dict(d))
        for link, g in new.items():
            o = posts.get(link)
            if o is None:
                posts[link] = g
                continue
            for x in [x for x in o + g if x.get("not_terms")]:        # terms found to be another player's are dropped from older copies too
                for y in o + g:
                    if norm(y.get("name") or "") == norm(x["name"]) and [y.get("years"), y.get("total")] == x["not_terms"] \
                            and y.get("noted", "") <= x.get("noted", ""):
                        y.update(years=None, total=None)
            core = lambda z: sorted((x.get("kind") or "", x.get("team") or "", norm(x.get("name") or "")) for x in z)
            first, same = min(x["time"] for x in o + g), core(o) == core(g)
            keep, other = (o, g) if max(x.get("noted", "") for x in o) >= max(x.get("noted", "") for x in g) and not (
                same and any(x.get("total") for x in g) and not any(x.get("total") for x in o)) else (g, o)
            for x in keep:
                x["time"] = first
                y = next((y for y in other if norm(y.get("name") or "") == norm(x.get("name") or "") and y.get("kind") == x.get("kind")), {})
                if y.get("total") and not x.get("total") and y.get("team") == x.get("team"):
                    x.update(years=y["years"], total=y["total"])
                for k in ("noted", "updated"):
                    if same and y.get(k, "") > x.get(k, ""):
                        x[k] = y[k]
            posts[link] = keep
    return sorted((d for g in posts.values() for d in g), key=lambda d: (d["time"], d["link"], d.get("name") or ""))


def active(deals, ign=None):
    """What the headlines say NOW: the newest deal per player wins, and a called-off deal cancels the ones before it."""
    if ign is None:
        f = ROOT / "data/headline_ignore.txt"
        ign = set(f.read_text().split()) if f.exists() else set()
    out, deals = {}, [d for d in deals if d["link"] not in ign]
    # Once ESPN lists a trade, its names replace the ones read from the story
    trades = [d for d in deals if d["kind"] == "traded" and d.get("src") == "ESPN"]
    for d in [d for d in deals if d.get("lead")]:
        main = {norm(x["name"]) for x in deals if x["link"] == d["link"] and not x.get("lead")}
        same = {norm(x["name"]) for x in trades if {x["team"], x["frm"]} == {d["team"], d["frm"]}}
        if main & same and norm(d["name"]) not in same:
            deals.remove(d)
    for d in sorted(deals, key=lambda d: d.get("updated") or d["time"]):
        k = norm(d["name"])
        if d["kind"] == "off":
            out.pop((k, d["group"]), None)
        else:
            g = (k, grp(d["kind"]))
            o = out.get(g)
            if o and d.get("src") == "ESPN" and o["team"] == d["team"] or o and o["kind"] == "minor" and d.get("src") == "ESPN":
                continue                                             # ESPN adds missing deals; the post has more detail
            d = dict(d, time=min(d["time"], o["time"])) if o else dict(d)      # still the same story: keep its first time (rule 10)
            if o and o["team"] == d["team"] and o["kind"] == d["kind"] and o.get("total") and not d.get("total"):
                d.update(years=o["years"], total=o["total"])
            out[g] = d
    return sorted(out.values(), key=lambda d: (d["time"], d["link"]))


def load(name):
    f = OUT / name
    return json.loads(f.read_text()) if f.exists() else []


def tracked(L, deals):
    """Deals about players in L, in the shape grade() expects."""
    names = {norm(v["name"]) for v in [*L["free_agents"].values(), *L["trades"].values()]}
    # ESPN gives only a date, so an entry from lock day could be from before the lock: never used for grading
    return [dict(d, player=norm(d["name"])) for d in active([d for d in deals if L["name"] == "current" or d.get("src") != "ESPN"
                                                              or d["date"] > L["lock_date"]]) if norm(d["name"]) in names]


def headlines(L):
    """Saved headlines plus new ones. The feed only holds the latest posts, so matches are kept. A failed feed changes nothing."""
    f = OUT / "headlines.json"
    H = json.loads(f.read_text()) if f.exists() else []
    names, seen = {norm(v["name"]) for v in [*L["free_agents"].values(), *L["trades"].values()]}, {h["link"] for h in H}
    fs = OUT / "feed_state.json"
    last = json.loads(fs.read_text())["newest"] if fs.exists() else ""
    stamp = lambda i: parsedate_to_datetime(i.findtext("pubDate")).astimezone(dt.timezone.utc).isoformat()
    try:
        items = ET.fromstring(urllib.request.urlopen(FEED, timeout=30).read()).findall(".//item")
        if not items:
            raise RuntimeError("empty feed")
        newest, caught = max(map(stamp, items)), not last or min(map(stamp, items)) <= last
        for page in range(2, 4 if os.environ.get("GITHUB_ACTIONS") else 13):      # we were off for a while: read the older pages we missed
            if caught:
                break
            time.sleep(2)
            try:
                more = ET.fromstring(urllib.request.urlopen(f"{FEED}?paged={page}", timeout=30).read()).findall(".//item")
            except Exception as e:
                print("   older news page unavailable:", page, type(e).__name__)
                newest = last                                         # try again from the same place next time
                break
            items += more
            caught = not more or min(map(stamp, more)) <= last
        else:
            if not caught:
                print("   more news was missed than the pages we can read; MLB and ESPN still cover official moves")
        write(fs, dict(newest=newest))
    except Exception as e:
        print("   news feed unavailable this time:", type(e).__name__, e)      # one try per run: no retries, no workaround
        items = []                                       # ESPN is still checked below
    fresh, now = [], dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    known = {norm(d["name"]): d["name"] for d in load("deals.json") if d["kind"] != "off"}
    known.update({norm(r["player"]): r["player"] for f_ in ("reported_moves.csv", "reported_extensions.csv", "reported_trades.csv") for r in rows(f_)})
    W = OUT / "current.watch.json"
    teams = json.loads(W.read_text()).get("teams", {}) if W.exists() else {}
    stored, unread = {}, load("unread.json")
    for d in load("deals.json"):
        stored.setdefault(d["link"], []).append(d)
    for i in items:
        title, link = (i.findtext("title") or "").strip(), (i.findtext("link") or "").strip()
        if not link.startswith("https://www.mlbtraderumors.com/"):
            continue
        body = i.findtext("{http://purl.org/rss/1.0/modules/content/}encoded") or i.findtext("description") or ""
        when = parsedate_to_datetime(i.findtext("pubDate")).isoformat()
        base = dict(link=link, title=title, time=when, updated=when, noted=now)
        found = deals_in(title, body, teams)
        prev = stored.get(link, [])
        lv = level(body)
        was_minor = lv is None and any(x["kind"] == "minor" and x["title"] == title for x in prev)
        if lv == "minor" or was_minor:                           # an update that doesn't say keeps the earlier answer
            found = [("minor" if k == "signed" else k, *rest) for k, *rest in found]
        found = [unreverse(d, prev) for d in found]               # rule 22: a later version never reverses who went where
        if any(x["kind"] == "traded" for x in prev) and all(x["title"] == title for x in prev):
            fresh += [dict(x, updated=when) for x in prev]      # rosters may have changed since, so keep who went where
            continue
        for kind, club, who, frm in found:
            text = i.findtext("description") if kind in ("signed", "extended") and len(found) == 1 else ""
            y, tot = own_terms(text, body, who, teams)
            if text and tot is None:
                y, tot = split_terms(body, who, teams)
            loose = list(terms_in(text))                        # what the old rule would have saved
            at = teams.get(norm(who), [])
            frm = frm or (at[0] if kind == "traded" and len(at) == 1 and at[0] not in (club, "FA") else None)
            fresh.append(dict(base, kind=kind, team=club, frm=frm, name=who, years=y, total=tot,
                              **(dict(not_terms=loose) if loose[1] and loose != [y, tot] else {})))
        sides = {(x[1], x[3] or (teams.get(norm(x[2])) or [None])[0]) for x in found if x[0] == "traded"}
        clubs = {c for p_ in sides for c in p_}
        if found and len(clubs) == 2 and None not in clubs and "FA" not in clubs:
            kept = [x for x in prev if x.get("lead")]
            if not kept and all(teams.get(norm(x[2])) in (None, [x[3] or (clubs - {x[1]}).pop()]) for x in found):      # nobody has moved yet
                named = {norm(x[2]) for x in found}
                kept = [dict(kind="traded", team=(clubs - {at}).pop(), frm=at, name=n, years=None, total=None, lead=True)
                        for k, (n, at) in others_in_trade(body, clubs, teams).items() if k not in named]
            fresh += [dict(base, **{k: x[k] for k in ("kind", "team", "frm", "name", "years", "total", "lead")}) for x in kept[:8]]
        who = [k for k in teams if len(k) > 7 and k in norm(title)]
        if not found and who and DEALISH.search(title) and not NOISE.search(title) and link not in {u["link"] for u in unread}:
            unread.append(dict(link=link, title=title, time=when, players=who))
        if labor_news(title) and link not in {u["link"] for u in unread}:
            unread.append(dict(link=link, title=title, time=when, players=[], labor=True))
        off = None if found else called_off(title, known)
        if off:
            unread = [u for u in unread if u["link"] != link]
        if off:
            fresh.append(dict(base, kind="off", group=off[0], team=None, name=known[off[1]], years=None, total=None))
        c = classify(title, names)
        if c and c[0] == "signed" and (lv == "minor" or was_minor):
            c = ("minor", *c[1:])
        if c and link not in seen:
            H.append(dict(link=link, title=title, time=parsedate_to_datetime(i.findtext("pubDate")).isoformat(),
                          kind=c[0], team=c[1], player=c[2]))
            seen.add(link)
    old_deals = load("deals.json")
    last = {(d["link"], d["kind"], d["team"], norm(d["name"])): d for d in old_deals}
    for d in fresh:                                  # unchanged posts keep the time we first saw this version
        o = last.get((d["link"], d["kind"], d["team"], norm(d["name"])))
        if o and (o["title"], o.get("updated"), o.get("not_terms")) == (d["title"], d["updated"], d.get("not_terms")) and (not d["total"] or (o["years"], o["total"]) == (d["years"], d["total"])):
            d["noted"] = o.get("noted", "")
    keep = espn(old_deals, teams)
    deals = merge_deals([d for d in old_deals if d.get("src") != "ESPN"], fresh, keep)
    unread = [u for u in unread if u["link"] not in {d["link"] for d in deals}][-40:]
    if unread != load("unread.json"):
        write(OUT / "unread.json", unread)
    if deals != old_deals:
        write(OUT / "deals.json", deals)
    H.sort(key=lambda h: h["time"])
    return H, bool(items)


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
            time.sleep(5)                                 # Cot's asks for 5 seconds between pages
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
    hand = lambda n: {norm(r["player"]): r for r in rows(n) if not r["source"].startswith("auto:")}       # automatic rows come from H instead
    moves, ext = hand("reported_moves.csv"), hand("reported_extensions.csv")
    for k, r in hand("reported_trades.csv").items():
        moves.setdefault(k, dict(team=r["team"], years="", total="", note=""))
    early = {norm(r["player"]): r["team"] for r in rows("reportcard_prelock.csv")} if prelock else {}      # rule 10: never graded
    ign = ROOT / "data/headline_ignore.txt"
    ign = set(ign.read_text().split()) if ign.exists() else set()
    locked_at, fas = dt.datetime.fromisoformat(L["locked_at"]), {norm(v["name"]) for v in L["free_agents"].values()}
    home = {norm(v["name"]): v["frm"] for v in L["trades"].values()}
    for h in H:
        p, kind = h["player"], h["kind"]
        counts = p in fas and grp(kind) == "signed" or p in home and (
            kind == "traded" and h["team"] != home[p] or kind == "extended" and h["team"] == home[p])
        if not counts or h["link"] in ign:
            continue
        if dt.datetime.fromisoformat(h["time"]) < locked_at:
            early.setdefault(p, h["team"])
        elif kind == "extended":
            ext.setdefault(p, dict(team=h["team"]))
        else:                                       # reported_moves.csv wins over a headline
            moves.setdefault(p, dict(team=h["team"], years=str(h.get("years") or ""), total=str(h.get("total") or ""), note=kind if kind != "signed" else "", minor=kind == "minor",
                                     not_terms=h.get("not_terms")))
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
            wrong = rep and rep.get("not_terms") and [was.get("years"), was.get("total")] == rep["not_terms"]      # rule 19
            if r["total"] is None and was.get("team") == r["team"] and was.get("total") and not wrong:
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
    links = {d["link"] for d in deals}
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
        moves(deals)
    print(now, name, json.dumps(card["summary"]))
    for n in news:
        print("   NEW:", n["name"], "|", n["before"], "->", n["after"], f"({n['source']})")
    return news


def moves(deals):
    """site/moves.json: recent moves, and whether the newest plans include each one. On any failure the last good file stays."""
    f = OUT / "current.watch.json"
    W = json.loads(f.read_text()) if f.exists() else {}
    if "teams" not in W:
        return
    today = dt.date.today()
    start = max(today - dt.timedelta(days=30), dt.date(2026, 11, 27)).isoformat()
    try:
        ab = {t["id"]: t["abbreviation"] for t in json.loads(get(f"{API}/teams?sportId=1&season=2026"))["teams"]}
        tx = json.loads(get(f"{API}/transactions?startDate={start}&endDate={today + dt.timedelta(days=1)}&sportId=1"))["transactions"]
        if len(ab) != 30:
            raise RuntimeError("incomplete team list")
    except Exception as e:
        print("   could not update the list of moves:", type(e).__name__, e)
        return
    g = ROOT / "data/headline_ignore.txt"
    ign = set(g.read_text().split()) if g.exists() else set()
    kinds, out = dict(SFA="signed", TR="traded", CLW="claimed", REL="released"), {}
    for t in tx:
        if t.get("typeCode") not in kinds or "person" not in t:
            continue
        to, frm = ab.get(t.get("toTeam", {}).get("id")), ab.get(t.get("fromTeam", {}).get("id"))
        kind = "minor" if t["typeCode"] == "SFA" and "minor league" in t.get("description", "").lower() else kinds[t["typeCode"]]
        if kind == "released":
            frm, to = frm or to, None
        if to or frm:
            n = t["person"]["fullName"]
            out[(norm(n), "signed" if kind == "minor" else kind)] = dict(
                date=t.get("date", ""), kind=kind, name=n, frm=frm, to=to, source="Official", years=None, total=None, link=None)
    said = [dict(d, date=dt.datetime.fromisoformat(d["time"]).astimezone(ZoneInfo("America/New_York")).date().isoformat()) for d in active(deals)]
    hand = []
    for n, kind in (("reported_moves.csv", "signed"), ("reported_trades.csv", "traded"), ("reported_extensions.csv", "extended")):
        for r in rows(n):
            day = re.findall(r"2026-\d\d-\d\d|2027-\d\d-\d\d", r["source"])
            if day and not r["source"].startswith("auto:") and r["team"] != "OFF":
                hand.append(dict(date=max(day), kind=kind, name=r["player"], team=r["team"], frm=r.get("frm"), link=None,
                                 years=int(float(r["years"])) if r.get("years") else None, total=float(r["total"]) if r.get("total") else None))
    for d in hand + said:                              # official wins on who and where; reports add the terms and the link
        k = (norm(d["name"]), grp(d["kind"]))
        o = out.get(k)
        if not o:
            if d["date"] >= start:
                out[k] = dict(date=d["date"], kind=d["kind"], name=d["name"], frm=d.get("frm"), to=d["team"], source="Reported",
                              years=d.get("years"), total=d.get("total"), link=d["link"])
        elif o["to"] == d["team"]:
            o["link"] = o["link"] or d["link"]
            if d.get("total") and not o["total"]:
                o.update(years=d["years"], total=d["total"])
            if o["kind"] == "minor" and o["source"] == "Reported":
                o["kind"] = d["kind"]
    live = {(norm(d["name"]), grp(d["kind"])) for d in said}
    for d in deals:
        k = (norm(d["name"]), d.get("group"))
        if d["kind"] == "off" and k not in live and (k not in out or out[k]["source"] != "Official"):
            out[k] = dict(date=d["time"][:10], kind="off", name=d["name"], frm=None, to=None, source="Called off", years=None, total=None, link=d["link"])
    for (key, _), m in out.items():
        at = W["teams"].get(key, [])
        if m["kind"] in ("signed", "traded", "claimed"):
            ok = "in" if m["to"] in at else "unknown" if not at else "next"
        elif m["kind"] == "extended":
            ok = "in" if key in W["extended"] else "next"
        elif m["kind"] in ("minor", "abroad"):
            ok = "next" if "FA" in at else "in"
        else:
            ok = "next" if m["kind"] == "released" and m["frm"] in at else "in"
        m["plans"] = ok
    for d in said:                                     # newest first; moves with only a date go after that day's timed ones
        m = out.get((norm(d["name"]), grp(d["kind"])))
        if m and m["link"] == d["link"]:
            m["time"] = d["time"]
    L = sorted(out.values(), key=lambda m: (m["date"], m.get("time") or "", m["total"] or 0), reverse=True)[:150]
    write(ROOT / "site" / "moves.json", dict(updated=dt.datetime.now().astimezone().isoformat(timespec="seconds"), built=W["built"], moves=L,
                                                 labor=[{k: u[k] for k in ("title", "link", "time")} for u in load("unread.json") if u.get("labor")
                                                        and u["link"] not in ign][-3:]))
    print("   recent moves:", len(L), "| not in the plans yet:", [m["name"] for m in L if m["plans"] == "next"],
          "| not in our player data:", [m["name"] for m in L if m["plans"] == "unknown"])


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
    teams = {}
    for r in rows("players.csv"):
        teams.setdefault(norm(r["name"]), []).append(r["team"])
    now = dt.datetime.now().astimezone()
    write(OUT / "current.watch.json", dict(name="current", data_day=day, locked_at="2026-11-01T00:00:00-04:00",
                                           lock_date=(now.date() - dt.timedelta(days=1)).isoformat(), built=now.isoformat(timespec="seconds"),
                                           typical_price=0, free_agents=fa, trades=trades, teams=teams,
                                           extended=sorted(norm(r["player"]) for r in rows("reported_extensions.csv")) + json.loads((ROOT / "data/extras.json").read_text())["extended"]))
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
    if os.path.exists("/usr/bin/osascript"):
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
