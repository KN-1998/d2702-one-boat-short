# One Boat Short | D2702 v1

A reproducible 96-hour disruption experiment for Seattle–Bainbridge Island (BI) and Seattle–Bremerton (BR). The two routes share Seattle but not all berths. This is a practice problem, not a WSF operating plan.

**Run (Python 3.11+, standard library):** `python run.py` rebuilds the 149 central and sensitivity comparisons and six event ledgers. `python -m unittest discover -s tests -v` checks physical constraints and counting. `python sweep.py --cases 32 --output check.csv` reproduces the first 32 paired stress environments (new file required). See `docs/` for evidence and interpretation.

## What does the first version say?
The Wednesday–Saturday summer grid contains 301 departures. No disruption: 94,116 modeled ferry-leg completions. Joint disruption: 94,897 completions **from a larger demand cohort**. These totals cannot be subtracted to claim the disruption helped. Against surge-only (same 95,054 entries), joint disruption raises queue exposure from 1,503,225 to 7,220,150 person-minutes, despite equal end-of-window completions. The BR daytime service gap grows from 90 to 605 minutes. Reporting only the final completion fraction would miss the disruption.

Preserve a car-capable service on both routes. Lending the remaining BR ferry to BI shortens BI's worst daytime gap by ten minutes but leaves BR with a full 960-minute observation window without a departure. Merely responding to the largest queue does not guarantee an improvement. First check use of an alternate compatible berth; seek a standby ferry quote before committing to passenger-only relief. None of these are unconditional procurement recommendations.

## Data & rights
Third-party PDFs, the contest statement, and raw workbooks are not distributed. Derived tables record source facts, not traveler identities. MIT applies to the original code and narrative; it does not relicense external source materials. `data/summer.csv` contains seasonal schedule and vehicle traffic categories, `data/departures.csv` historical departure facts, and `data/connection.csv` a separately dated onward-service scenario. Queue arrivals and load profiles are **synthetic**, anchored to Q3 volumes; there is no measured queue, full-network ridership forecast or crew-duty roster here.

## Update: what the second week actually validates
Read `docs/第一版核验与交接.md` for the evidence ledger, report-review decisions and assumptions. The earlier headline is a **quarterly scenario**, not the best observed two-way series. The operator workbook records fare redemptions. On 285 matched sailed return records the walk-on field is always zero: that is not evidence of empty ferries. `heldout_scores.csv` therefore scores passenger fields only from Seattle. Vehicle fields are reported separately by direction. `opening_cases.csv` is a deliberately retained reporting-field diagnostic, **not** a demand estimate. `direction_cases.csv` varies unobserved return passenger demand around a quarterly scenario; these are not probabilities. `persistence.csv` compares queues to an equal-demand surge-only reference; `quote_screen.csv` compares each charter to its own dispatcher without a charter. The car-service gap excludes passenger-only sailings.

**Two reproduction levels.** Default run requires only the distributed schedule/history and Python standard library. To rebuild the optional fare-based summaries from an authorized local WSF extract, install `tableauhyperapi` for the extraction step only, run `python tools/extract_loads.py PATH_TO_EXTRACT.hyper`, then `python run.py --local-fares`. Original workbook, row-level fare fields and the private reference report are not redistributed. A local copy of the matching workbook is needed for exact reproduction; a live refresh may differ. Consult the Chinese handover for the source fingerprint.

See the field-facing operations note in `docs/operations-note.md` and the equal-demand, quarterly Seattle-to-Bremerton queue chart in `docs/queue.svg`. Rebuild the chart with `python tools/plot_queue.py`.

## Q5 pilot and Q4 conditional charter screening

`python q5.py` rebuilds the public 12-environment paired pilot (36 policy runs), per-direction results, dispatch log, one auditable sailing and the charter mobilization screen (135 rows). `python q5.py --local-fares` also reconstructs the aggregate comparison over the original 216 fare-proxy environments from an authorized local extract; only aggregate counts are released; optional direction and scenario details are local and Git-ignored. Read `docs/第五问配对与询价.md` for the derivation, immutable baseline, guard limitations and quote conditions, and `docs/五问对应与班次复算.md` for the writing and traceability index. The guarded rule kept the fixed allocation in every tested environment: no gain over fixed is claimed. The two-line target is simulated and does not establish an operating guarantee.

## Q5 follow-up: berth permission versus dispatch

`python q5_followup.py` rebuilds the 32 paired berth/policy runs and the eight repair-information runs. Alternate berth permission is compared against no permission under **each** policy; guarded dispatch is compared against fixed assignment with identical permission. Both routes meet the directional vehicle-gap targets in all eight alternate-berth environments, but the guarded rule never borrows a vessel and has no separate gain. A target can be met while queues remain above the same-demand reference at hour 96. See `docs/第五问泊位与信息续验.md` for source pages, assumptions, first blocked call and paired output index.

## Q5 sensitivity: a slip is useful only if the hull and clock agree

`python q5_access.py` runs 224 fixed-allocation comparisons (eight physical environments, 28 access cases each), using matched demand and the same fleet and schedule. With prior permission for every modeled hull, all four directional car-gap targets were met in 8/8 environments with no extra handling time, 5/8 with five extra minutes per S2 operation, and 2/8 with ten. With permission arriving an hour after closure and no added handling time, 4/8 met the target. These are scenario counts, not probabilities. See [the source and assumption record](docs/第五问备用泊位可兑现条件.md), `results/q5_access_*`, and the [operations memo](docs/operations-note.md). This extension does not estimate charter or cross-route dispatch benefits.

## Complete modeling handoff (not a contest paper)

[版本更新（2026-12-02）](docs/版本更新.md) records what changed from the `6758281` handoff to the `3028b0b` model snapshot.

[五问建模完整版](docs/建模完整版.md) ties the original two equations and their adaptations to the five decisions, audited evidence, sensitivities and limits. `python final_audit.py` regenerates the public direction-by-mode cohort, connection, and equal-demand disruption tables. `charter_gate.py` is the conditional procurement gate; it neither predicts benefits from a live queue nor automatically authorizes an award.

From a Git checkout, run `python tools/verify_public.py` for the public release check. It rebuilds the published public outputs in a temporary directory, compares them with the checkout, runs the unit tests, and audits a 32-environment stress sample. Its S2 verifier checks the published overlap between vehicle-gap compliance and queue recovery directly from the four directional records. The fare-based tables and full stress summary are separate reproduction paths described above and in `docs/长跑验收.md`.

Run `python tools/report_evidence.py` to regenerate [the evidence table for the English report](results/report_evidence.csv). Each row records the question, exact source table and row key, field, value, unit and interpretation. The table includes the BR2 worked example and the two BR1 sailings in the S2 authorization timing comparison. Run `python tools/verify_q5_access.py` for the S2 gap and recovery counts and matched authorization timing checks.
