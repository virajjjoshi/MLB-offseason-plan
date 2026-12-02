"""Check the report card's grading on made-up results (no network, real files untouched). Usage: test_reportcard.py"""
import contextlib
import hashlib
import io
import json
import tempfile
from pathlib import Path

import reportcard as R

tmp = Path(tempfile.mkdtemp())
(tmp / "data/reportcard").mkdir(parents=True)
(tmp / "site").mkdir()
R.ROOT, R.OUT = tmp, tmp / "data/reportcard"
(tmp / "data/reported_moves.csv").write_text(
    "player,team,years,total,note,source\nReported Guy,BOS,3,60,agreed,x\nOverseas Guy,OFF,,,signed in NPB,x\n"
    "Camp Guy,OFF,,,reported minor-league deal (SEA),x\nNo Terms,NYM,,,reported,x\nMixed Guy,BOS,2,20,agreed,x\n")
(tmp / "data/reported_extensions.csv").write_text("player,team,terms,source\nStay Put,SEA,5 years,x\n")
(tmp / "data/reportcard_prelock.csv").write_text("player,team,source\nEarly Guy,NYY,x\nEarly Trade,CHC,x\n")
p = lambda n, price, yrs, picks: dict(name=n, war=2.0, price=price, years=yrs, picks=picks)
R.headlines = lambda L_: ([], True)
L = dict(name="t", locked_at="2026-11-30T17:39:37-05:00", lock_date="2026-11-30", typical_price=7.0, free_agents={
    "1": p("Match Guy", 20, 2, {"NYY": ["allin"], "BOS": ["realistic"]}), "2": p("Wrong Team", 10, 1, {"LAD": ["allin"]}),
    "3": p("Reported Guy", 30, 1, {"BOS": ["allin"]}), "4": p("Minor Guy", 5, 1, {"SEA": ["allin"]}), "5": p("Overseas Guy", 5, 1, {}),
    "6": p("No Pick", 8, 4, {}), "7": p("Still Free", 9, 1, {"SD": ["allin"]}), "8": p("No Terms", 9, 1, {"NYM": ["allin"]}),
    "9": p("Camp Guy", 5, 1, {}), "10": p("Mixed Guy", 10, 2, {"BOS": ["allin"]}), "11": p("Early Guy", 10, 1, {"NYY": ["allin"]})},
    trades={"21": dict(name="Moved Right", war=2, frm="SEA", picks={"CHC": ["allin"]}),
            "22": dict(name="Moved Wrong", war=2, frm="SEA", picks={"CHC": ["allin"]}),
            "23": dict(name="Stay Put", war=2, frm="SEA", picks={"CHC": ["allin"]}),
            "25": dict(name="Early Trade", war=2, frm="SEA", picks={"CHC": ["allin"]}),
            "24": dict(name="Waiting Guy", war=2, frm="SEA", picks={"CHC": ["allin"]})})
AB = {1: "NYY", 2: "BOS", 3: "SEA", 4: "CHC", 5: "TEX"}
tx = lambda i, code, to, d="signed free agent X.": dict(person={"id": i}, typeCode=code, toTeam={"id": to}, date="2026-12-01", description=d)
TX = [tx(1, "SFA", 1), tx(2, "SFA", 5), tx(4, "SFA", 3, "signed free agent to a minor league contract."), tx(6, "SFA", 4),
      tx(10, "SFA", 1), tx(11, "SFA", 1), tx(25, "TR", 4), tx(21, "TR", 4), tx(22, "TR", 5)]
feed = lambda i, t, note: dict(player={"id": i}, newTeam={"id": t}, notes=note)
FEED = [feed(1, 1, "Two-Year Contract"), feed(2, 5, "One-year contract"), feed(6, 4, "Two-year contract"), feed(10, 1, "One-Year Contract")]
COTS = {("NYY", "Match Guy"): (2, 44.0), ("TEX", "Wrong Team"): (1, 16.0), ("CHC", "No Pick"): (2, 16.0)}
R.feeds = lambda L_: (AB, TX, FEED)
R.cots_terms = lambda t, n, c: COTS.get((t, n))
F, T = R.grade(L, {})
f, t = {r["name"]: r for r in F}, {r["name"]: r for r in T}
want = {"Match Guy": ("Signed", "Match", "Hit", "Hit"), "Wrong Team": ("Signed", "Different team", "Too low", "Hit"),
        "Reported Guy": ("Signed", "Match", "Too high", "Too short"), "Minor Guy": ("Minor-league deal", None, None, None),
        "Overseas Guy": ("Left MLB", None, None, None), "No Pick": ("Signed", None, "Hit", "Too long"),
        "Still Free": ("Available", None, None, None), "No Terms": ("Signed", "Match", None, None),
        "Camp Guy": ("Minor-league deal", None, None, None),
        "Early Guy": ("Before lock", None, None, None),
        "Mixed Guy": ("Signed", "Different team", None, "Close")}      # official NYY beats reported BOS; the reported $ is ignored
bad = [(n, w, got) for n, w in want.items()
       for got in [(f[n]["status"],) + tuple(f[n].get(k) for k in ("team_grade", "price_grade", "years_grade"))] if got != w]
tw = {"Moved Right": "Match", "Moved Wrong": "Traded elsewhere", "Stay Put": "Extended", "Waiting Guy": "Waiting", "Early Trade": "Before lock"}
bad += [(n, w, t[n]["status"]) for n, w in tw.items() if t[n]["status"] != w]
s = R.summary(L, F, T)
if (s["team"]["n"], s["team"]["matches"], s["team"]["chance"], s["team"]["waiting"]) != (5, 3, .2, 1):
    bad.append(("team summary", s["team"]))
if (s["price"]["n"], s["price"]["hits"]) != (4, 2) or (s["years"]["n"], s["years"]["hits"], s["years"]["close"]) != (5, 2, 1):
    bad.append(("price/length summary", s["price"], s["years"]))
if (s["trades"]["n"], s["trades"]["matches"], s["trades"]["extended"], s["trades"]["waiting"]) != (2, 1, 1, 1):
    bad.append(("trade summary", s["trades"]))

# files: first update, a later change is logged, a failed feed keeps the card, an edited lock is refused
lf = R.OUT / "t.locked.json"
lf.write_text(json.dumps(L))
(R.OUT / "t.sha256").write_text(hashlib.sha256(lf.read_bytes()).hexdigest())
card = lambda: (R.OUT / "t.card.json").read_text()
with contextlib.redirect_stdout(io.StringIO()):
    first = R.update("t")
    if first:
        bad.append(("the first update should not report news", first))
    TX.append(tx(7, "SFA", 2))
    news = R.update("t")
if [(n["name"], n["after"]) for n in news] != [("Still Free", "Signed BOS")]:
    bad.append(("news", news))
if json.loads((tmp / "site/reportcard.json").read_text()) != json.loads(card()):
    bad.append(("site copy differs from the card",))
before = card()


def broken(_):
    raise RuntimeError("incomplete MLB data")


def stops(label, text):
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            R.update("t")
        bad.append((label, "did not stop"))
    except SystemExit as e:
        if text not in str(e):
            bad.append((label, str(e)))
    if card() != before:
        bad.append((label, "the card changed"))


R.feeds = broken
stops("failed feed", "last good card was kept")
lf.write_text(json.dumps(dict(L, typical_price=99)))
stops("edited lock", "changed after it was locked")

# news headlines
R.feeds = lambda L_: (AB, TX, FEED)                # undo the pretend outage above
names = {R.norm(n) for n in ("Gleyber Torres", "Steven Okert", "Zack Littell", "Jeremy Peña", "Luis Robert Jr.", "J.P. Crawford")}
for title, w in {"Phillies To Sign Gleyber Torres": ("signed", "PHI"), "Red Sox Re-Sign J.P. Crawford": ("signed", "BOS"),
                 "Twins, Steven Okert Agree To Deal": ("signed", "MIN"), "Rays Sign Zack Littell To Minors Contract": ("minor", "TB"),
                 "Reds To Sign Zack Littell To Minor League Deal": ("minor", "CIN"), "Orioles Sign Luis Robert": ("signed", "BAL"),
                 "Astros, Jeremy Peña Agree To Seven-Year Extension": ("extended", "HOU"), "Astros Extend Jeremy Peña": ("extended", "HOU"),
                 "White Sox Acquire Jeremy Peña": ("traded", "CWS"), "Cubs Acquire Jeremy Peña From Astros": ("traded", "CHC"),
                 "Phillies Interested In Gleyber Torres": ("mention", None), "Phillies Have Discussed Jeremy Peña Trade": ("mention", None),
                 "Phillies Sign Gleyber Torres, Steven Okert": ("mention", None), "Mets Close To Deal With Gleyber Torres": ("mention", None),
                 "Yankees Not Likely To Sign Gleyber Torres": ("mention", None), "Dodgers Sign Someone Else": None}.items():
    c = R.classify(title, names)
    if (c and c[:2]) != w:
        bad.append(("headline", title, "wanted", w, "got", c))
# any exact deal headline, and contract terms
for title, w in {"Mets To Sign Riley Thompson": ("signed", "NYM", "Riley Thompson"), "Twins Sign Edmundo Sosa": ("signed", "MIN", "Edmundo Sosa"),
                 "Reds To Sign Pavin Smith To Minor League Deal": ("minor", "CIN", "Pavin Smith"),
                 "Rays, Drew Rasmussen Agree To Extension": ("extended", "TB", "Drew Rasmussen"),
                 "Yankees Claim Philip Abner, Outright Chase Hampton": None, "Si Hwan Roh Expected To Remain in KBO": None,
                 "Mets Sign Two Relievers, Two Others": None, "Padres Sign A And B": None}.items():
    if R.deal_in(title) != w:
        bad.append(("deal headline", title, R.deal_in(title)))
for text, w in {"signed right-hander X to a two-year, $7MM contract, reports": (2, 7.0), "agreement on a one-year, $12MM contract.": (1, 12.0),
                "agreed to a one-year deal worth $13MM. Boyd": (1, 13.0), "It&#8217;s a one-year deal worth $2.5MM, plus a club option worth $2.75MM": (1, 2.5),
                "on a two-year deal, per Passan. The contract is worth $17.5MM": (None, None), "worth a guaranteed $72MM": (None, None),
                "turned down a three-year, $40MM offer before taking a two-year, $30MM deal": (None, None),
                "a one-year, $900MM contract": (None, None), "": (None, None), None: (None, None)}.items():
    if R.terms_in(text) != w:
        bad.append(("terms", text, R.terms_in(text)))
# rule 19: terms must be this player's. The Laureano post really gave only Varsho's price
br = lambda n: f'<strong><a href="https://www.baseball-reference.com/x">{n}</a></strong>'
lau = ("<p>Dec. 1: The Phillies and Laureano have now agreed to terms.</p><p>Nov. 30: The Phillies added one outfielder when they agreed to a "
       f"one-year, $12MM contract with {br('Daulton Varsho')}. They are in talks with {br('Ramón Laureano')}.</p>")
for text, body, who, known_, w in [
        (lau, lau, "Ramón Laureano", {}, (None, None)), (R.plain(lau), "", "Ramón Laureano", {"daultonvarsho": ["PHI"]}, (None, None)),
        ("It is a one-year, $6MM deal for Laureano. " + R.plain(lau), lau, "Ramón Laureano", {}, (1, 6.0)),
        ("Varsho got a one-year, $12MM deal.", lau, "Ramón Laureano", {}, (None, None)),
        ("He signed a two-year, $20MM deal with the Cubs last winter.", "", "A Guy", {}, (None, None)),
        ("Luis Robert Jr. agreed to a two-year, $20MM deal.", f"{br('Luis Robert Jr.')}", "Luis Robert Jr.", {"luisrobertjr": ["BAL"]}, (2, 20.0)),
        ("It's a six-year, $83MM agreement, per Jon Heyman of the New York Post.", br("Mason Miller"), "Mason Miller", {"masonmiller": ["SD"]}, (6, 83.0))]:
    if R.own_terms(text, body, who, known_) != w:
        bad.append(("own terms", text, R.own_terms(text, body, who, known_)))
for text, w in {"<p>The Pirates have added a pair of players on minor league agreements.</p><p>Catcher Yohel Pozo is next.</p>": "minor",
                "<p>TODAY: Barnes re-signed with the Dodgers on a new minor league deal, according to MLB.com.</p>": "minor",
                "<p>Dec. 1, 9:40am: He signed a minor league deal.</p>": "minor",
                "<p>The Rays are signing Jeffrey Springs on a one-year, $4MM deal.</p><p>They also have minor league deals.</p>": "major",
                "<p>The Pirates are signing Connor Wong to a major league deal.</p>": "major",
                "<p>Pittsburgh has officially announced the signing.</p><p>He had a minor league deal.</p>": None,
                "<p>The Cubs signed Joe Smith, who was on a minor league deal last year.</p>": None, "": None}.items():
    if R.level(text) != w:
        bad.append(("minor or major league", text, R.level(text)))
for body, who, w in [
        ("<p>The Cardinals officially announced their one-year contract with right-handed reliever Pete Fairbanks. It's reportedly a $4MM guarantee "
         "for the client. Fairbanks can make an additional $10MM in performance bonuses.</p>", "Pete Fairbanks", (1, 4.0)),
        ("<p>The Rangers announced a three-year deal with starter Shota Imanaga that includes a mutual option for 2030. The client is reportedly "
         "guaranteed $51MM.</p>", "Shota Imanaga", (3, 51.0)),
        ("<p>Craig Kimbrel has agreed to a major league contract. The deal is worth $1.5MM. He could earn up to $1.5MM more in bonuses.</p>", "Craig Kimbrel", (None, None)),
        ("<p>Dec. 1, 9:40am: Laureano is guaranteed $10MM.</p><p>Nov. 30: The Phillies agreed to a one-year, $12MM contract with Daulton Varsho.</p>",
         "Ramón Laureano", (None, None)),
        ("<p>He agreed to a one-year deal. Last winter he signed a two-year, $20MM contract. He'll earn $5MM.</p>", "A Guy", (1, 5.0)),
        ("<p>He agreed to a one-year deal worth $5MM, and there's a $7MM club option.</p>", "A Guy", (None, None)),
        ("<p>The Mets added a one-year deal with Joe Smith and will pay Al Jones $5MM.</p>", "Joe Smith", (None, None))]:
    if R.split_terms(body, who, {"aljones": ["NYM"]}) != w:
        bad.append(("split terms", who, R.split_terms(body, who, {"aljones": ["NYM"]})))
# rule 22: the Seymour swap was read after rosters moved him, which sent him back
old = [dict(kind="traded", name="Carson Seymour", team="TOR", frm="SF", noted="1"), dict(kind="traded", name="Carson Seymour", team="SF", frm="TOR", noted="2")]
for d, w in [(("traded", "SF", "Carson Seymour", "TOR"), ("traded", "TOR", "Carson Seymour", "SF")),
             (("traded", "TOR", "Carson Seymour", "SF"), ("traded", "TOR", "Carson Seymour", "SF")),
             (("traded", "NYY", "Carson Seymour", "TOR"), ("traded", "NYY", "Carson Seymour", "TOR")),
             (("traded", "SF", "Brendan Cellucci", "TOR"), ("traded", "SF", "Brendan Cellucci", "TOR")),
             (("signed", "SF", "Carson Seymour", None), ("signed", "SF", "Carson Seymour", None))]:
    if R.unreverse(d, old) != w:
        bad.append(("a later version reversed a trade", d, R.unreverse(d, old)))
angels = "<p>signed Will Benson, Bailey Falter and Zack Short. Like Falter, he left Cincinnati. Benson ran. Falter, Short</p>"
for title, body, w in [
        ("Yankees Trade José Caballero To Mariners", "", [("traded", "SEA", "José Caballero", "NYY")]),
        ("Mariners To Reacquire José Caballero From Yankees", "", [("traded", "SEA", "José Caballero", "NYY")]),
        ("Rockies Acquire Davis Martin, Luis Castillo From White Sox", "", [("traded", "COL", "Davis Martin", "CWS"), ("traded", "COL", "Luis Castillo", "CWS")]),
        ("Twins Sign Taj Bradley To Five-Year Extension", "", [("extended", "MIN", "Taj Bradley", None)]),
        ("Twins Sign Edmundo Sosa To Two-Year Deal", "", [("signed", "MIN", "Edmundo Sosa", None)]),
        ("D-Backs Sign LaMonte Wade, Jonathan Hernández To Minor League Deals", "", [("minor", "AZ", "LaMonte Wade", None), ("minor", "AZ", "Jonathan Hernández", None)]),
        ("Angels Add Benson, Falter, Short On Minor League Deals", angels, [("minor", "LAA", n, None) for n in ("Will Benson", "Bailey Falter", "Zack Short")]),
        ("Angels Add Benson On Minor League Deal", "", []), ("Cubs Sign Joe Smith, Designate Al Jones", "", []),
        ("Yankees Trade Rumors", "", []), ("Yankees To Trade For José Caballero", "", []), ("Mets Sign Three Players", "", [])]:
    if R.deals_in(title, body) != w:
        bad.append(("deals in headline", title, R.deals_in(title, body)))
for title, w in {"Padres' Deal With Shane Bieber Falls Through": ("signed", "shanebieber"), "Deal With Shane Bieber Won't Be Completed": ("signed", "shanebieber"),
                 "Padres' Trade For Shane Bieber Will Not Be Completed": ("traded", "shanebieber"), "Shane Bieber's Extension Called Off": ("extended", "shanebieber"),
                 "Shane Bieber Deal Could Be Called Off": None, "Shane Bieber, Ty France Deals Called Off": None,
                 "After Padres Deal Falls Through, Shane Bieber Seeks Team": None, "Somebody Else's Deal Falls Through": None}.items():
    if R.called_off(title, {"shanebieber", "tyfrance"}) != w:
        bad.append(("called off", title, R.called_off(title, {"shanebieber", "tyfrance"})))
for title, w in [("Pirates, Mitch Keller Agree To Minor League Deal", [("minor", "PIT", "Mitch Keller", None)]),
                 ("A's Agree To Minor League Deals With Joey Wiemer, Luke Little", [("minor", "ATH", "Joey Wiemer", None), ("minor", "ATH", "Luke Little", None)]),
                 ("Reds To Sign Cole Sulser To Major League Contract", [("signed", "CIN", "Cole Sulser", None)]),
                 ("Reds, Jimmy Herget Agree To Major League Deal", [("signed", "CIN", "Jimmy Herget", None)]),
                 ("David Bednar To Accept Qualifying Offer From Yankees", [("signed", "NYY", "David Bednar", None)]),
                 ("Tanner Rainey Signs With NPB\u2019s Hokkaido Nippon-Ham Fighters", [("abroad", "OFF", "Tanner Rainey", None)]),
                 ("KBO\u2019s SSG Landers Sign Lyon Richardson", [("abroad", "OFF", "Lyon Richardson", None)]),
                 ("Red Sox To Trade Connelly Early To Nationals For Curtis Mead", [("traded", "WSH", "Connelly Early", "BOS"), ("traded", "BOS", "Curtis Mead", "WSH")]),
                 ("Cubs Acquire Clay Holmes, Tyrone Taylor From Mets For Jefferson Rojas",
                  [("traded", "CHC", "Clay Holmes", "NYM"), ("traded", "CHC", "Tyrone Taylor", "NYM"), ("traded", "NYM", "Jefferson Rojas", "CHC")])]:
    if R.deals_in(title) != w:
        bad.append(("more headline wording", title, R.deals_in(title)))
at = dict(maikelgarcia=["KC"], brycemiller=["SEA"], loganevans=["SEA"], coltemerson=["SEA"], joshsmith=["TEX"], adammacko=["TOR"], other=["SEA"])
sw = "Royals, Mariners Swap Maikel Garcia For Bryce Miller In Six-Player Deal"
if R.deals_in(sw, "", at) != [("traded", "SEA", "Maikel Garcia", "KC"), ("traded", "KC", "Bryce Miller", "SEA")] or R.deals_in(sw) \
        or R.deals_in(sw, "", dict(at, brycemiller=["KC"])) or len(R.deals_in("Rangers, Blue Jays To Swap Josh Smith, Adam Macko", "", at)) != 2:
    bad.append(("swaps", R.deals_in(sw, "", at)))
story = ("<p>The <a>Mariners</a> announced Wednesday that Maikel Garcia is going to Seattle in exchange for Bryce Miller and Logan Evans. "
         "Seattle gets a partner for Colt Emerson.</p>")                    # a real mistake in testing: Emerson was never traded
if set(R.others_in_trade(story, {"KC", "SEA"}, at)) != {"maikelgarcia", "brycemiller", "loganevans"}:
    bad.append(("players in a trade story", R.others_in_trade(story, {"KC", "SEA"}, at)))
for text, w in [("Acquired RHPs Luis Castillo and Davis Martin from the Chicago White Sox in exchange for LHP Sean Sullivan and C Douglas Veliz.",
                 {("Luis Castillo", "COL"), ("Davis Martin", "COL"), ("Sean Sullivan", "CWS"), ("Douglas Veliz", "CWS")}),
                ("Acquired 3B Jace Jung from Detroit for cash. Sent RHP Brett Kerry outright to Salt Lake (PCL).", {("Jace Jung", "COL")}),
                ("Acquired LHP Henry Lalane from the New York Yankees in exchange for LF Heliot Ramos. Recallled RHPs Tristan Beck and Carson Seymour.",
                 {("Henry Lalane", "COL"), ("Heliot Ramos", "NYY")}),      # a real ESPN typo
                ("Agreed to terms with SP Bailey Falter on a minor league contract. Released 1B Tyler Locklear.", {("Bailey Falter", "COL")})]:
    if {(x[2], x[1]) for x in R.espn_deals("COL", text)} != w:
        bad.append(("ESPN entry", text, R.espn_deals("COL", text)))
if R.called_off("Mets Backed Out Of Trade Sending Clay Holmes To Diamondbacks", {"clayholmes"}) != ("traded", "clayholmes"):
    bad.append(("backed out",))
dl = lambda link, t, kind, team, name="A B", noted="", total=None, **k: dict(dict(link=link, time=t, updated=t, noted=noted, kind=kind, team=team, name=name, years=2 if total else None, total=total), **k)
v1, v2 = dl("x", "1", "signed", "SD", noted="n1", total=9.0), dl("x", "5", "signed", "SF", noted="n2")
for q in ([v1], [v2]), ([v2], [v1]):                                  # a corrected post wins in either order, and keeps its first time
    z = R.merge_deals(*q)
    if [(x["team"], x["time"], x["total"]) for x in z] != [("SF", "1", None)]:
        bad.append(("a corrected post", z))
if [x["total"] for x in R.merge_deals([dl("x", "1", "signed", "SD", noted="n1")], [dl("x", "1", "signed", "SD", total=9.0)])] != [9.0]:
    bad.append(("terms found later must be kept",))
w1, w2 = (lambda: dl("x", "1", "signed", "SD", noted="n1", total=12.0)), (lambda: dl("x", "1", "signed", "SD", noted="n2", not_terms=[2, 12.0]))
w3 = lambda: dl("x", "1", "signed", "SD", noted="n3", total=6.0, not_terms=[2, 12.0])
for q, w in [((w1(), w2()), None), ((w2(), w1()), None), ((w1(), w2(), w2()), None), ((w1(), w2(), w3()), 6.0)]:
    z = R.merge_deals(*[[x] for x in q])
    if [x["total"] for x in z] != [w]:
        bad.append(("another player's terms must be dropped for good", z))
same = R.merge_deals([v1], [dict(v1)])
if same != [v1]:
    bad.append(("an unchanged post must not change", same))
off = dl("o", "3", "off", None, group="signed")
now_ = lambda *d, ign=(): [(x["team"], x["time"]) for x in R.active(list(d), set(ign))]
for got, w in [(now_(v1, dl("y", "2", "signed", "LAD")), [("LAD", "1")]), (now_(v1, off), []), (now_(v1, off, ign=["o"]), [("SD", "1")]),
               (now_(v1, off, dl("z", "4", "signed", "NYM")), [("NYM", "4")]), (now_(v1, ign=["x"]), []),
               (now_(v1, dict(off, group="traded")), [("SD", "1")])]:
    if got != w:
        bad.append(("what headlines say now", got, w))
es = lambda t, kind, team, name="A B", **k: dl("espn:" + name + team, t, kind, team, name, src="ESPN", date="2026-12-02", **k)
mn = dl("x", "1", "minor", "SD")
if [(x["kind"], x.get("src")) for x in R.active([mn, es("2", "signed", "SD")], set())] != [("minor", None)]:
    bad.append(("ESPN must not turn a minor-league deal into a major-league one",))
T1 = [dl("t", "1", "traded", "SEA", "Main Guy", frm="NYY"), dl("t", "1", "traded", "NYY", "Real Guy", frm="SEA", lead=True),
      dl("t", "1", "traded", "NYY", "Wrong Guy", frm="SEA", lead=True)]
E1 = [es("2", "traded", "SEA", "Main Guy", frm="NYY"), es("2", "traded", "NYY", "Real Guy", frm="SEA")]
if {x["name"] for x in R.active(T1 + E1, set())} != {"Main Guy", "Real Guy"} or len(R.active(T1, set())) != 3:
    bad.append(("ESPN must correct the players named in a story", [x["name"] for x in R.active(T1 + E1, set())]))
m = R.merge_deals([dict(link="a", time="1", years=None, total=None)], [dict(link="a", time="1", years=2, total=9.0), dict(link="b", time="0")])
if [(x["link"], x.get("total")) for x in m] != [("b", None), ("a", 9.0)]:
    bad.append(("merging deals", m))
h = lambda p_, kind, team, t, link: dict(player=R.norm(p_), kind=kind, team=team, time=t, link=link, title="x")
late, soon = "2026-12-01T10:00:00+00:00", "2026-11-30T22:38:26+00:00"      # soon = 71 seconds before the lock
TX[:] = [x for x in TX if x["person"]["id"] != 7]
HL = [h("Still Free", "signed", "SD", late, "a"), h("Waiting Guy", "traded", "CHC", late, "b"), h("No Pick", "mention", None, late, "c")]
F2, T2 = R.grade(L, {}, HL)
g = {r["name"]: r for r in F2 + T2}
if (g["Still Free"]["status"], g["Still Free"].get("team_grade"), g["Still Free"]["source"]) != ("Signed", "Match", "reported") \
        or g["Waiting Guy"]["status"] != "Match" or g["No Pick"]["source"] != "official":
    bad.append(("headline grading", g["Still Free"], g["Waiting Guy"]["status"]))
g = {r["name"]: r for r in R.grade(L, {}, [h("Still Free", "signed", "SD", soon, "a"), h("Reported Guy", "signed", "NYY", late, "d")])[0]}
if (g["Still Free"]["status"], g["Still Free"]["team"], g["Still Free"].get("team_grade")) != ("Before lock", "SD", None):
    bad.append(("a headline from before the lock must not be graded", g["Still Free"]))
if g["Reported Guy"]["team"] != "BOS":
    bad.append(("reported_moves.csv must beat a headline", g["Reported Guy"]))
(tmp / "data/headline_ignore.txt").write_text("a\n")
g = {r["name"]: r for r in R.grade(L, {}, [h("Still Free", "signed", "SD", late, "a")])[0]}
if g["Still Free"]["status"] != "Available":
    bad.append(("an ignored headline must do nothing", g["Still Free"]))
print("report card test problems:", len(bad))
for b in bad:
    print("  ", b)
raise SystemExit(bool(bad))
