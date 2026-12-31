# Changes

## 2026-12-23 — Backup for late Yahoo daily rows (no rule change)

- Yahoo's daily table often has no SPY/QQQ row for the newest session until the next morning (15 and 22 Dec), so the
  evening runs failed and sent failure emails, although Yahoo's quote feed already had the official 4 PM close.
- The run now uses that official close when the daily row is missing (`fill_adjusted_session_from_regular_close`).
  It must be the right session and stamped at the exchange close. A dividend going ex that day is applied to earlier
  adjusted closes once. Only the newest session can be filled; any other gap, a split-size move or an unvalidated
  quote still stops the run. Supersedes the 16 Dec note that a run never writes without the daily adjusted close.
- The pinned 4:03 PM monitor code is unchanged.

## 2026-12-16 — Pre-open retry runs added (no rule change)

- Yahoo's SPY daily row for 15 Dec was still blank at 5:29 AM ET on 16 Dec, so all three delayed runs deferred and no
  later attempt existed before the open. Added 06:17, 09:17, 11:17, 12:17 and 13:17 UTC runs (Tue-Sat).
- Safeguards unchanged: a run still refuses to write state.json without Yahoo's adjusted daily close.

## 2026-12-02 — Nightly Action schedule fixed (no rule change)

- GitHub ignores `timezone:` on schedules, so the Action ran at 12:20/12:40/1:10 PM ET (17:20/17:40/18:10 UTC) — mid-session, when Yahoo shows today's live price and the prior close cannot be confirmed. It deferred, then the 1:10 PM attempt failed (BOT FAILURE 2 Dec). It only "worked" before when GitHub delayed runs past midnight.
- Now 22:20/22:40 UTC with a final 23:10 UTC attempt = 5:20/5:40/6:10 PM EST (one hour later in EDT), after Nasdaq's 5:15 PM final close.
- If GitHub delays a scheduled run into the next trading session, the run now skips cleanly (no BOT FAILURE) and the next evening's run catches up. Pinned code unchanged.

## 2026-11-30 — Daily Telegram message retired (owner-approved; no rule change)

- The GitHub Action still runs every weekday and still commits state.json (the Claude 4:03 PM monitor reads it),
  but `TELEGRAM_SILENT=true` stops the daily Telegram report. The "BOT FAILURE" Telegram alert still sends,
  because a failed run means state.json was not updated.
- Kyle's alert channel is now the Claude scheduled monitor (push notification). Signals, rules and state are unchanged.
- The live monitor pins revision f854177 for code, so this commit does not change any trade instruction.

## 2026-11-28 — Top-7 BROKERAGE exit speed 40%/10 from 30 Nov 2026 (owner-approved)

- From sessions on/after 2026-11-28 (first live session 30 Nov) the brokerage Top-7 breaker uses Nasdaq 30-day vol >= 40% for
  10 days (same as the Roth), was 45% for 25 (BROK_A). MA path, re-entry and cash slot unchanged.
  `brok_top7_params(session)` picks the set; the report shows BROK_40_10 from then.
- Why: 45%/25 sits next to a drawdown cliff (one notch slower: max DD -85% to -94%); 40%/10 is on a
  flat area and scores better after tax at $400k, $1M and $1M+MA-surtax rates.
- Kyle chose to start immediately rather than at the January rebalance (first planned date).

## 2026-11-28 — Top-7 Rules A and B (owner-approved; message text only)

- Rule A: every session from 15 Dec to the year's last close, the short message adds a countdown
  reminder to keep stocks that stay in the basket (trim or top up to the new weight; no
  sell-and-rebuy), because Kyle may trade before 31 Dec.
- Rule B: a Top-7 buy in a Roth/IRA within 30 days after a taxable loss sale of the same
  stock now reads "RULE B: don't buy X ... before <day 31>; find and buy a comparable fund or
  peer stock, or a 2x fund on X; switch on <day 31>". No ticker is suggested unless Kyle saved
  one in `substitutes`. The wash-window-ending line now reminds to switch the stand-in back.
- No signal, weight, basket or parameter changed. Research: TOP7_BROKERAGE_IMPROVEMENT_2026-11.md.

## 2026-11-28 — Nasdaq final-value deadline follows the actual close (early-close fix)

- The bot accepted the Nasdaq Composite close only when stamped 5:15 PM or later. On the
  27 Nov 2026 early close (1:00 PM) the final value was stamped 2:15 PM, so the final run
  refused it and sent a failure alert. The deadline is now 75 minutes after that session's
  close (5:15 PM on normal days, 2:15 PM on half-days). No signal or rule changed.

## 2026-11-27 — Early monitor may read the 4 PM Nasdaq figure (read-only path only)

- The read-only monitor (`monitor_mode` + dry run) may use the Nasdaq Composite value
  published at the close, before the 5:15 PM correction deadline, so its 4:03 PM message can
  include Top-7. It is flagged `nasdaq_preliminary`, and the message says so only when
  30-day volatility is within half a point of a Top-7 limit.
- `main()` also returns `top7_key` (Top-7 positions and pending orders) so a later final
  check can tell whether the instruction changed.
- The delivering Telegram bot is unchanged: it still waits for the final 5:15 PM value.

## 2026-11-27 — Report survives a basket data gap; SNDK split baseline (no rule change)

- Cause of the nightly failures since the 20 Nov close: SNDK split 8-for-1 on 2026-11-20 and
  Yahoo's SNDK daily history has had blank rows since. The bot refused to report without
  every basket close.
- `top7_basket.json`: SNDK `baseline_close` 275.24 -> 34.405 (same price, split-adjusted).
- New `split_adjusted_basket_config`: if a baseline differs from split-adjusted history by a
  whole-number split factor it is rescaled with a note; any other large mismatch is an error.
- Basket gap handling: on the final (or a manual) attempt, if the ratchet has ALREADY fired
  on the complete history, the report is sent with a note. The ratchet never un-fires within
  a year, so later missing prices cannot change the Roth signal. If the ratchet has not
  fired, the bot still refuses, as before. Earlier attempts still wait for the data.
- Walkers, ratchet, NAV formula and all parameters are untouched (hash test unchanged).

## 2026-11-27 — Short daily message with early warnings (display only)

- Telegram now sends a short message: trades first (one line per account, with the
  dividend-reinvestment reminder under any leveraged Roth buy), then `WATCH` lines when a
  level is close, then nothing else. A quiet day is one line.
- New `short_report.py` holds the wording and the "how close is close" levels (3% from a
  moving average, 3 volatility points, 5% from the dip trigger, 5 points from the Roth
  cushion, 5 days from a Top-7 day-count, 3 of 5 re-entry days, 3 days to a wash-sale
  window end). It reads values the strategy code already computed.
- No signal, rule, parameter or holding changed. The full report is still built, returned
  as `text`, and printed to the run log; the short one is returned as `short_text`.

## 2026-11-27 — two-account leveraged rules (local review candidate)

- Top-7's rising-unemployment defensive fund is IEF; non-rising remains S&P 500.
- Leveraged defensive routing is IEF/USFR using first-release UNRATE and a rounded
  tenths comparison. Unadjusted price fallbacks fail closed.
- TQQQ Roth exits after one failing close; brokerage after four. Independent -20%
  dip entries re-arm only near a new all-time adjusted QQQ high.
- Brokerage uses 3x only. Roth uses QLD/SSO until the 30%/10% adjusted-tax-cost
  cushion and loss window clear. TQQQ has the 5% floor and entry lock; UPRO only
  the entry lock. Calendar windows are inclusive through day 30.
- Replaced the November 11 blanket 2x substitution/day-31 swap with this joint
  policy. Household wash monitoring remains; a 3x retirement buy is suppressed
  during a supplied household taxable-loss window.
- Model assumptions and dated observed facts are separate. No model fill becomes
  a confirmed holding. The checked-in seed can be overridden by a read-only
  spouse export, explicit tax cost, or updated observed-state file.
- Dividend reinvestment is OFF in both Roth IRAs per the owner. Future Roth cash
  distributions are not modelled as purchases; historical and unexpectedly
  observed real DRIPs still count. Every leveraged Roth buy/swap has the owner's
  exact reminder; holds, exits and brokerage buys do not.
- SPY/QQQ calculations use Adj Close; regular-price checks compare RawClose and
  preserve adjusted rows. QQQ history is full-history for its all-time high.
- Added complete W/X golden ledgers, rule/adapter/rendering tests and a bounded
  multi-part Telegram renderer. The existing scheduler safety gates are retained.

This code only computes and reports. It has no broker order API. Research has
historical overfitting and simplified tax accounting; TQQQ's deep drawdowns and
UPRO's remaining wash clashes are not removed by this change. No push/deployment
is part of this local review candidate.

### Owner addendum 2 — Top-7 message-only wash warnings

- Check each constituent on a basket BUY instruction (and an explicitly supplied
  January plan). Roth/IRA loss-window warnings are distinct from an identified
  taxable account's own deferral note. January sales also check prior Roth buys.
- Optional `state.json` `substitutes` contains only owner choices; default is empty.
  No automatic stock substitution, signal, weight or holdings-logic change occurs.

### Claude review 1 — unemployment availability

- Prefer a verified snapshot, then FRED initial releases, then the original
  revised latest API / fredgraph CSV route. A key/snapshot is optional; only
  failure of all sources blocks the report.
- Print the exact first-release or revised-figures provenance line in every
  routed report and midday reminder, including each Telegram message chunk.
- No policy, signal parameters, Top-7 basket or golden accounting changes.

## 2026-11-30 — Household plan (local review candidate)

2026 Roth ratchet exception; split-aware taxable replacement absorption; forward
planned-loss purchase blocks and MU/DRAM watch; explicit TQQQ/QLD restriction;
combined taxable 50/40/10 and Roth+HSA 50/50 monthly band checks, December preview,
manual Schwab input and missing-value reporting; Rules 1/3 lot-based wait guards;
VTI/VOO holding names; dormant new Roth UPRO allocation. Added policy regressions
and offline hash-verified monitor review mode. Production revision/schedule pins
are intentionally left for Claude's merge/re-pin. No orders, delivery or deployment.

Source refresh: incorporated the newly written 215.69-share Katelyn taxable TQQQ
hold exception (no off-signal exit), with newer confirmed-sale and historical
counterexamples; documented the corrected 11-month-end 2027 membership rule.

## 2026-12-31 — 2027 basket and rotation facts

- `top7_basket.json`: 2027 basket SNDK 39.44 / DELL 38.13 / PANW 16.50 / MU 5.93 (owner's PANW
  override for 2027 only). Baseline = the 28 Dec 2026 closes, the day every account bought it.
  The Roth runup ratchet (G60/S25) is active again for this basket.
- `joint_state_seed.json`: `top7_reset_completed` 2026-12-28 (January band check runs on 4 Jan);
  actual 28 Dec MU and LRCX loss sales replace the 28–31 Dec MU plan, so MU is clear for the
  Roths/HSA from 28 Jan 2027 (was 31 Jan); the Roths' DELL/PANW buys of 28 Dec; the UPRO sleeve
  holds UPRO in 1514 since 29 Dec.
- Messages: the "January rebalance" WATCH line stops once this December's rotation is recorded;
  a confirmed loss sale no longer says "confirm actual sale dates".
- No signal, weight-rule, timing or routing change. The unused "go-live 22–24 Dec" text stays: it
  can only print before 22 Dec 2026.

