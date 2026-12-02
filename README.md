# Winter Title Board

What should each MLB team do this winter to win the 2027 World Series? Each team has a Realistic plan and an All-In plan,
each tested over 40,000 simulated seasons. Every team also gets a label (Go for it, Improve but don't go all in, or Build for later),
its biggest needs, and backup options when any fit the rules. This is a free fan project and is not affiliated with MLB or any club.

## Report card
The picks were saved on November 30, 2026 at 5:39 p.m. ET. They can't be changed without failing their checksum, so we can't
change our answers later. **The report card keeps updating. Only the picks are locked.** The rules are in [RULES.md](RULES.md).

GitHub checks about every 30 minutes (it can run late):
- MLB's public data for official signings and trades
- [MLB Trade Rumors](https://www.mlbtraderumors.com/)' public RSS feed for reported deals.
  Only clear deal headlines count, never rumors. The start of a trade story can add other players on the two clubs.
- ESPN's transaction list, as a second source for signings and trades
- Cot's Baseball Contracts' public payroll sheets for contract terms

If a check fails, the last good report card stays up.

**Plans and odds update automatically too.** The full model is too big to run here, so it runs on the owner's computer when there are
new deals and that computer is on. New plans go up only if they pass a rule audit, math and believability checks, and website tests.
**Nobody reads them first.** If anything fails, the last good plans stay up. Until a rebuild, moves that can't happen are switched off.

## Fix something by hand
Edit the file on GitHub and commit it. The site updates itself.
- `data/headline_ignore.txt`: links to wrong headlines or deals that fell through, one per line
- `data/reported_moves.csv`: reported deals and terms the feed missed (`player,team,years,total,note,source`, total in $M)
- `data/reported_extensions.csv`: reported extensions (`player,team,terms,source`)
- `data/reportcard_prelock.csv`: deals reported before the picks were saved, which are never graded (`player,team,source`)

To check right away: **Actions > Update report card and publish site > Run workflow**.

## Run it on your computer
    cd site && python3 -m http.server 8790        # then open http://localhost:8790
    cd src && python3 test_reportcard.py          # test the grading
    python3 src/reportcard.py update              # check now (run from the main folder)

The updater uses only Python's standard library, so there is nothing to install.
