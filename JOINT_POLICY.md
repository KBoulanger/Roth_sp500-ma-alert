# Joint policy and observed facts

`joint_strategy.py` is the deterministic W/X accounting replay and decision logic.
`joint_runtime.py` adapts read-only facts and renders the same instructions for
Telegram and both monitor entry points. The family account identifiers in the
seed are last-four only. Normalized model balances are not actual account values.

The seed is a dated observation, not a promise that subsequent modeled trades
filled. Edit `joint_state_seed.json` with a new `as_of` when supplying corrections,
including per-sleeve `dip_armed` (boolean or `roth`/`brokerage` mapping). Model state
is stored under `_joint`; confirmed observations are cached separately from model
fills. A missing export retains the dated fixed facts. Never infer a fill from a
calendar date or turn a model target into an observed holding.

Optional `SPOUSE_RH_EXPORT` / `--facts` reads the spouse export described by the
handoff. `positions`, `open_lots`, `transactions` and `loss_sales` are read-only.
Explicit `strategy_facts` may supply per-sleeve observations directly. A tax lot's
`tax_cost_basis` is total adjusted USD, divided by matched quantity; alternatively
use explicit `tax_cost_per_share`. No average fill price is substituted for tax
cost. Ambiguous quantities/basis remain unknown. Core model anchors use one
modeled share, not the actual account size. If pre-seed deferred loss amounts are
unknown, the retirement cushion is not confirmed until adjusted tax-lot cost is
provided. Brokerage rebuys are still permitted under the entry-lock rule.

`LOSS=SYM@timestamp@gain@account` remains a facts input for compatibility; it no
longer activates blanket substitutions. Only negative taxable gains enter the
watch. UTC executions are converted to New York trade dates. Roth/IRA losses do
not enter the taxable-loss watch. All retirement buys, including real DRIPs,
remain purchases. After 2026-11-27 the model holds Roth distributions as cash;
only an explicit discretionary model allocation can spend that cash. Unexpected
real post-confirmation DRIPs are retained and flagged, never erased.

Unemployment comes from FRED/ALFRED UNRATE initial releases (`output_type=4`) using
release dates, not observation-month dates. The preferred route accepts `FRED_API_KEY`
or `UNEMPLOYMENT_SNAPSHOT`: a JSON object with `first_release: true`, `as_of`, and
at least four consecutive monthly `observations` with `date`, `value` and
`release_date`. `as_of` must cover the signal date. Review 1 restores the original revised FRED latest API / fredgraph CSV path
when the verified snapshot or first-release API is unavailable; no key is required
for CSV. Snapshot and first-release failures, including insufficient observations,
advance to the next source. Only failure of every source blocks the report.
Every report, midday reminder and Telegram chunk states first-release provenance
or the exact revised-figures warning. Revised observations have no asserted
historic release dates: the current three-month delta drives current routing,
while unknown historical release timing remains unknown (not invented PIT data). Do not put API keys in this repository or in messages.

The UPRO next-close exit matches X's net-position convention: a passing close at
the scheduled exit close restores IN. This does not prove whether an unseen
same-close sell/rebuy occurred. Timing remains TQQQ same-day after-hours,
UPRO exits next-close MOC and entries same-day after-hours; Top-7 next-close MOC.
The full Telegram scheduler still waits for final Nasdaq data. Early post-close
monitors can report leveraged sleeves while retaining Top-7 if Nasdaq is not final.

Run tests with `python -m unittest discover -v`. Historic gzip fixtures include
independent W/X expected ledgers and input hashes. `--dry-run` never sends Telegram
or saves state. `--fixture` is accepted only with `--dry-run`. The normal code has
no broker connection or order mutation method.

Top-7 warnings (Addendum 2) do not change signals, holdings, NAV or weights.
`state.json` has an optional `substitutes` mapping (default `{}`); for example,
`{"MU":"DRAM"}` is an owner-selected example, never a default recommendation.
Monitor callers can supply the same mapping through their state/facts JSON.
The optional `top7_accounts` mapping identifies the target taxable account for
its own-window note; if identity is unknown, the household watch is still shown
without pretending the loss was in that same account. An explicit
`top7_rebalance_plan` is a list of user-supplied buy/sell records with symbol,
account, taxable flag, date and a negative gain/expected_gain for a proposed loss
sale. It adds forward- and before-window warnings, not a new January signal.

## Household plan effective 30 November 2026

Authority: owner-provided `Investment strategy implementation.docx`, Section 3,
`CURRENT PLAN — as of 2026-11-30`, plus the 30 November implementation brief.
Historical replays before 30 November retain their original behavior.

- The 2026 Roth basket has **no ratchet**. Its old July ratchet exit is removed
  from the operational state; the D-asym circuit breaker still applies. G60/S25
  resumes for a confirmed 2027 basket, including an explicitly configured
  22–24 December rotation. The calendar never assumes a rotation occurred.
  Supply the new basket, weights, execution baseline and baseline closes; no
  future basket or fill is invented. A 2027 config is accepted from 22 December.
- Taxable Top-7 defensive holding is VTI; retirement is VOO; both use IEF when
  the existing unemployment rule calls for it. SP500 remains an index name in
  signal descriptions, never a new holding name.
- `stock_splits` and `taxable_replacement_buys` are confirmed owner facts.
  `unabsorbed_losses` scales execution-date share counts to a common split basis
  and consumes taxable replacement shares once, in earliest-acquisition order.
  Only full coverage removes a loss from Rule B; partial/unknown coverage still
  blocks. Loss history is retained for tax reporting. Eligibility starts the day
  after the confirmed replacement buy. The supplied SNDK loss is 17.041 × 8 =
  **136.328** shares; the 140-share taxable purchase covers it from 1 December.
  `taxable_account_aliases` and `merged_taxable_accounts` identify repeated
  receipts for the merged Kyle account; matching repeated amounts preserve the
  original share evidence. A distinct/unknown loss is never silently cleared.
- `planned_loss_sales`: objects with `symbol`, `taxable: true`, `start`, `end`
  (or a single `date`), account label/last four optional. Retirement purchases
  are blocked from start −30 through end +30 inclusive. Update/cancel the plan
  explicitly when actual sales change. MU's 28–31 December range conservatively
  blocks through **30 January**, permitting buys **31 January 2027**; actual
  sales may change the safe date. Saved MU stand-in is DRAM (owner-selected).
  Existing MU shares are kept; a WATCH is never an instruction to sell them.
- `retirement_purchase_blocks` supports additional owner restrictions. The
  current plan explicitly forbids both TQQQ and QLD until 10 December. New
  retirement purchases respect this; existing holdings are not forcibly sold.
  Roth UPRO/SSO allocation is dormant under 50/50/0; the brokerage UPRO sleeve
  remains active, and an existing Roth UPRO/SSO lot retains its exit handling.

### Monthly values and grouping

Check the first XNYS session each month. In January, check on/after the explicitly
supplied `top7_reset_completed` date: the first January session at or after that
completed reset. Without confirmation, the January check is deferred. On
1 December show holdings versus targets and the **go-live 22–24 Dec — no
rebalance trades before then** notice; no rebalance moves are generated.

Taxable group: 1324 + optional unmerged 9577 + 1514; targets 50/40/10, inclusive
bands 40–60 / 32–48 / 8–12. After merging 9577 into 1324, omit 9577 or supply zero
so money is counted once. Roth group: 7217 + 6134 + HSA; targets 50/50/0, bands
40–60. HSA is all Top-7, offset by the Roths' TQQQ sleeve. ESA and each cousin
remain separate 50/50 manual checks. Outside-plan assets must be excluded before
supplying sleeve totals (TSLA, SPCX, crypto, Savings, Taxes, custodial and 401(k)).

Supply **market value in USD**, not cost, with a same-session `as_of`:

```json
{"as_of":"2026-12-01","accounts":{
  "1324":{"Top-7":70000,"TQQQ":25000,"UPRO":0},
  "1514":{"Top-7":0,"TQQQ":0,"UPRO":5000},
  "7217":{"Top-7":30000,"TQQQ":45000,"UPRO":0},
  "6134":{"Top-7":10000,"TQQQ":15000,"UPRO":0}
}}
```

These are **synthetic example values**. Pass via `--household-values FILE` /
`HOUSEHOLD_VALUES_JSON`, a local `household_values.json`, or facts/export
`household_values`. Missing/stale/incomplete values produce no invented dollar
amounts or claim that all sleeves pass. The existing spouse export does not
supply complete Kyle account values or unambiguous cash-sleeve allocation;
its quantities/average prices are not converted into guessed sleeve balances.
The monitor's read-only collector must supply this new input before live checks.
Account values and proposed lots are not carried forward in cached bot state.

Value a sleeve even while it is out: USFR/IEF assigned to TQQQ/UPRO stay in that
sleeve; Top-7's VTI/VOO/IEF remain Top-7. Katelyn taxable VOO counts as UPRO until
its actual replacement; her TQQQ counts as TQQQ. SOXX counts as Top-7. Shared
USFR/IEF and account cash require explicit sleeve attribution; do not double
count them across sleeves. Household totals cover only supplied in-plan assets.

Optional `--schwab-values FILE` / `SCHWAB_VALUES_JSON` defaults to local
`schwab_values.json`, for example `{"HSA":{"Top-7":20000}}` (synthetic).
`Kyle HSA` and `Kyle HSA (Schwab)` are accepted aliases. Use current manual
values; this file has no freshness timestamp in the owner's requested schema.
ESA/cousin values never enter the household target. Missing HSA prints exactly
`HSA value not provided — Roth group check uses Robinhood Roths only`.

A strict band breach produces approximate transfers back to **full targets**,
including all underweight sleeves. Use new money first. These are allocation
amounts conditional on confirming eligible lots, not execution instructions.
Taxable sells must be long-term or loss lots; no short-term gains. Robinhood
lot selection remains manual/default. The program does not choose or sell lots.

### Rules 1 and 3

For a known proposed loss lot (`symbol`, `taxable: true`, `date`, negative
`gain`/`expected_gain`), compare confirmed `retirement_purchases` in the prior
inclusive 30 days. `household: false` explicitly excludes ESA/cousin buys;
`separate_retirement_accounts` can list their last-four identifiers. HSA buys
belong in the household list. Missing lot P&L is unknown, not a loss or a gain.

- `rebalance_sales`: proposed lots for a monthly check. Rule 1 blocks the
  displayed transfer plan when a supplied loss lot conflicts.
- `top7_sale_lots`: current proposed taxable Top-7 exit lots, with gain evaluated
  at the intended execution. A Rule 3 conflict suppresses the blanket Top-7
  exit in both short output and MOC orders and prints `wait to day 31 (date)`.
  Eligible lots may be handled manually; the bot does not split an exit.
- `top7_rebalance_plan`: explicit dated January buys/sells also receive Rule 3
  wait warnings. For a monthly planned sell, use `reason: "rebalance"` for Rule 1.

Lot/date coverage is only as complete as supplied facts; a suggested allocation
move never proves lot eligibility. Refresh proposals and actual buys before the
execution. Nothing submits orders, edits settings, sends a monitor message or
confirms fills. Dry runs never send Telegram or persist state.

### Review and monitor pins

The review branch includes both monitor wrappers from `monitor-scripts` so the
shared changes and input flags can be reviewed together. Their production
`REVISION` and `PINS` remain unchanged. Candidate replay requires
`--repo LOCAL --fixture FIXTURE --review-manifest monitor/review_manifest.json`.
The manifest verifies every shared source, including `household_policy.py`, and
is permitted **only with offline fixtures**. No floating-main execution is added.
Claude must merge/re-pin the shared revision, add `household_policy.py` to
production pins, update the midday wrapper integrity hash, and update scheduled
hashes before deploying. This branch alone does not activate live monitor changes.

An optional complete read-only export can also calculate sleeve totals directly:
set `plan_values_complete: true`, supply each position's current `market_value`,
explicit `sleeve` for USFR/IEF (split rows if needed), and `plan_cash_values` for
every included account, with all three sleeve keys and explicit zeros. TQQQ/QLD
map to TQQQ; UPRO/SSO and Katelyn taxable VOO map to UPRO; basket names, saved
Top-7 stand-ins, SOXX, taxable VTI and retirement VOO map to Top-7. Outside-plan
TSLA/SPCX/MTUM and excluded accounts are omitted. Unknown attribution or missing
market value is rejected; average purchase price never substitutes for value.
The export timestamp is converted to New York before the freshness check.

### Source refresh during implementation

The authoritative CURRENT PLAN changed during this run. The updated pointer
retired the duplicate Word file and moved change records into
`Change records (history)/`. The current primary document remains authoritative.
Two substantive updates were incorporated:

- Katelyn taxable **215.69 TQQQ bought 27 November** is an explicit owner hold
  even while the signal is off. Seed `holding_exceptions` suppresses its signal
  exit/mismatch instruction and adds one WATCH. It is kept in the TQQQ sleeve.
  This does not change the replay or generate a buy. The dated owner holding
  overrides older snapshots, never a newer confirmed export showing a sale.
  A larger actual position needs manual lot/quantity handling; no blanket exit
  of the protected shares is emitted. The exception remains until the owner
  disables/removes it; no expiration or fill is invented.
- The 2027 membership requirement is **at least 11 month-ends of 2026 and still
  a member at year-end**, with MRNA excluded and energy kept. This repository
  consumes an explicitly supplied basket; it does not select the future basket.
  No speculative 2027 basket was added and the 2026 basket file is unchanged.
