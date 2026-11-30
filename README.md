# One Boat Short | D2702 v1

A reproducible 96-hour disruption experiment for Seattle–Bainbridge Island (BI) and Seattle–Bremerton (BR). The two routes share Seattle but not all berths. This is a practice problem, not a WSF operating plan.

**Run (Python 3.11+, standard library):** `python run.py` rebuilds the 149 central and sensitivity comparisons and six event ledgers. `python -m unittest discover -s tests -v` checks physical constraints and counting. `python sweep.py --cases 32 --output check.csv` reproduces the first 32 paired stress environments (new file required). See `docs/` for evidence and interpretation.

## What does the first version say?
The Wednesday–Saturday summer grid contains 301 departures. No disruption: 94,116 modeled ferry-leg completions. Joint disruption: 94,897 completions **from a larger demand cohort**. These totals cannot be subtracted to claim the disruption helped. Against surge-only (same 95,054 entries), joint disruption raises queue exposure from 1,503,225 to 7,220,150 person-minutes, despite equal end-of-window completions. The BR daytime service gap grows from 90 to 605 minutes. Reporting only the final completion fraction would miss the disruption.

Preserve a car-capable service on both routes. Lending the remaining BR ferry to BI shortens BI's worst daytime gap by ten minutes but leaves BR with a full 960-minute observation window without a departure. Merely responding to the largest queue does not guarantee an improvement. First check use of an alternate compatible berth; seek a standby ferry quote before committing to passenger-only relief. None of these are unconditional procurement recommendations.

## Data & rights
Third-party PDFs, the contest statement, and raw workbooks are not distributed. Derived tables record source facts, not traveler identities. MIT applies to the original code and narrative; it does not relicense external source materials. `data/summer.csv` contains seasonal schedule and vehicle traffic categories, `data/departures.csv` historical departure facts, and `data/connection.csv` a separately dated onward-service scenario. Queue arrivals and load profiles are **synthetic**, anchored to Q3 volumes; there is no measured queue, full-network ridership forecast or crew-duty roster here.
