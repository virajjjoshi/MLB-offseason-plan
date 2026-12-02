# Free agency report card: rules written 2026-11-30 about 4:15 p.m. ET, before any locked player has signed
1. The final pre-deadline plans (v9) are locked with a SHA-256 checksum. Later plans never replace them. Newer versions get their own lock.
2. Plans say what a club SHOULD do. They do not predict what it WILL do. A team match is not proof a plan was good, and a miss is not proof it was bad.
3. TEAM (free agents in at least one plan):
   - "Match" = a major-league deal with a club whose Realistic or All-In plan picked him. "Different team" = any other MLB club.
   - Minor-league deal, overseas or retired = not graded. Unsigned on Opening Day 2027 = "Unsigned", not graded.
   - Always shown next to the number expected from random guessing: for each decided player, clubs that picked him / 30.
4. PRICE (every free agent in the locked pool, picked or not): yearly value vs the locked formula price, before any plan markup (up to 15%).
   "Hit" = within $3M or 20% of the real price, whichever is larger. Also shown: average miss, vs guessing the locked typical price for all.
5. LENGTH (same players): "Hit" = exact, "Close" = off by 1 year. Average miss is shown next to guessing 1 year for everyone.
   Options do not count as years. Only guaranteed years do.
6. TRADES: "Match" = traded to a club whose plan targeted him. "Traded elsewhere" = any other club. "Extended" = his club extended him.
   "Not traded" is set only on Opening Day 2027. Only the target's move is graded, not the package. Chance baseline as in rule 3.
7. Only moves after the lock count. Reported deals count but are labelled "reported". Official data replaces them if it differs, and every
   change is logged. Deals with no public dollars are not price-graded until a source lists them.
8. If a data feed fails or looks incomplete, the last good card is kept. The card always shows the time of its last successful update.
9. How added players PERFORM is checked after the 2027 season (projected vs actual WAR, no matter who signs them).

## Added 2026-11-30 about 4:35 p.m. ET, still before the lock
10. Deals were being reported minutes apart. If a deal, trade or extension is later found to have been reported BEFORE the lock, the player
    goes in `data/reportcard_prelock.csv` with a source and time, and is shown as "Before lock" and never graded, good or bad.
    Missed before the lock, not graded, listed here so they are not hidden (our yearly price before markup, then the real deal):
    Daulton Varsho: $20.4M for 2 years vs $12M for 1 (Phillies). Too high. Clay Holmes: $12.6M for 1 year vs $17M for 2 (Dodgers). Too low.
    Paul Blackburn: $7.7M for 2 years vs $6M for 2 (Yankees). A hit, also not graded.
    Matthew Boyd: $13.5M for 1 year(s) vs $13M for 1 (Rays). A hit. Not graded.
    (Corrected at 4:36 p.m., before the lock. An earlier draft had prices from older runs. Predicted lengths come from the saved v8 forecast.)

11. Added 2026-11-30 about 4:55 p.m., before the lock: the full-bidding run started now is the last one. If it passes every check, its picks are
    locked after one more news check. Deals reported while it runs go in `reportcard_prelock.csv` (rule 10), not another rerun. A real
    rule or data error still means a fix and a new run.

## Added 2026-11-30 about 6:05 p.m. ET, after the lock and before any grade existed
12. Gleyber Torres (Phillies): MLB Trade Rumors posted it at 5:38:26 p.m. ET, 71 seconds before the 5:39:37 p.m. lock. Our Phillies All-In
    plan picked him, so it would have been a team match. Rule 10 applies: "Before lock", not graded.
13. MLB Trade Rumors' public RSS feed is now checked automatically. Only exact deal headlines count ("<Team> To Sign <Player>",
    "<Team>, <Player> Agree To Deal" or "... Extension", "<Team> Extend <Player>", "<Team> Acquire <Player>"). They count as "reported" (rule 7).
    Any other headline naming a player is listed as news and never graded. Posts from before the lock trigger rule 10 automatically.
    Official MLB data always wins, then `reported_moves.csv`, then headlines. A wrong headline or a deal that falls through goes in
    `data/headline_ignore.txt`. This adds a source. It does not change how anything is graded.

## Added 2026-11-30 about 6:30 p.m. ET, before any grade existed
14. Contract terms: if an exact deal headline's post states one clear "N-year ... $X MM" deal, those terms are used until official or Cot's terms
    are found. If the post is unclear, no terms are used. Official data and `reported_moves.csv` still come first.
15. Plans are now rebuilt automatically. That never changes the locked picks. The newest plans are tracked separately
    (`current.watch.json` -> `site/status.json`) only to switch off moves that can't happen. That tracking is never graded.

## Added 2026-11-30 at 11:05 p.m. ET. The first grade (Myles Straw, 11:19 p.m.) came later and did not depend on these rules
16. More headline wording now counts as a deal: "<Team> Trade <Player> To <Team>", "Reacquire", "<Team> Sign <Player> To ... Extension",
    "<Team> Sign <Player> To ... Deal", "Add ... On Minor League Deals", and lists of players. Added after the wording "Yankees Trade José
    Caballero To Mariners" was missed. None of the players in the headlines we had missed were locked picks.
17. Corrections. The newest version of a post replaces older ones, and a later deal headline replaces an earlier one for the same player. The first
    post time is always kept, so a correction can't get around rule 10. If a headline plainly says one known deal fell through or was called off,
    that report no longer counts and the player goes back to "Available" or "Waiting" (guesses like "could fall through" never count).
    Reports added by hand to `reported_trades.csv` count like the ones in `reported_moves.csv`. Official MLB data still always wins.

## Added 2026-12-01 at 12:18 AM ET
18. More sources. (a) ESPN's transaction list counts as "reported". Signings count only for players we list as free agents, trades only if the player was
    with the club he left. It gives only dates, so entries dated on or before lock day are never used for grading. (b) More headline wording,
    including both sides of "Trade X To B For Y" and "Swap X For Y", qualifying offers, and deals in Japan or Korea ("Left MLB").
    "Backed out of" and "nixes" also mean a deal is off (rule 17). (c) The opening of a trade story can add players now on one of the two clubs.
    Once ESPN lists the trade, its names replace those. Official MLB data still always wins. At this point the only grades are Myles Straw's two
    hits, and these sources didn't change them.

## Added 2026-12-01 at 10:30 AM ET, after Ramón Laureano's deal was posted
19. Fixes a mistake in rule 14. Terms now come only from sentences that name no other player and aren't about an earlier deal. Laureano's post
    gave only Daulton Varsho's price (1 year, $12M), and the report card wrongly used it: the price was graded a miss and the length a hit.
    Both grades are removed until his own terms are found. Our pick was $5.4M for 1 year, so removing the price miss helps us and removing the
    length hit hurts us. **This rule was written after seeing that grade.** On 30 single-player deals in saved posts, it changed only his terms.
    Terms found to belong to someone else are also dropped where they were saved. No picks or grading ranges changed.

## Added 2026-12-01 about 2:25 PM ET. No locked pick or grade was affected
20. A "<Team> To Sign <Player>" headline can be about a minor-league deal ("Pirates To Sign Yohel Pozo, Patrick Monteverde"). If the story's first
    sentence says minor-league deal, and doesn't mention a major-league deal or a dollar amount, it counts as one. With the same headline, a later
    version that doesn't say keeps that answer. In saved posts this changed 3 of 30 signing stories, and all 3 were minor-league deals.

## Written 2026-12-01 about 10:50 PM ET, before any of this code or its results
21. Terms split across sentences ("agreed to a one-year contract ... Fairbanks will earn $4MM"). Only when rule 14/19 finds no terms. Only the
    story's first paragraph (the newest dated update, if any), and only sentences that name no other player and aren't about an earlier deal.
    Length: exactly one "N-year" or "one-year" phrase about a deal, contract, pact or agreement. Money: exactly one dollar amount in a sentence about
    guaranteed money, worth, salary or what he will earn. Sentences about bonuses, incentives, options, buyouts, posting fees or signing bonuses don't count.
    **Test before use** on every saved story: the three hand-entered cases (Laureano, Fairbanks, Kimbrel) are checked, every terms result that
    already exists must stay the same, and every new result is checked by hand against the story. Any wrong result = not installed.

## Added 2026-12-02 about 12:10 AM ET. No locked pick or grade was affected
22. Once a story has said which way a player went in a trade, a later version of the same story can't reverse it. "Blue Jays, Giants Swap
    Carson Seymour For Brendan Cellucci" was read after our rosters had already moved Seymour, so it sent him back to San Francisco. A "swap"
    headline doesn't say who went where, so we used rosters to decide. Seymour's trade (Giants to Blue Jays) was added by hand.
