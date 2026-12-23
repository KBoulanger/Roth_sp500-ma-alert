"""Backup for a late Yahoo daily row: use the validated official close."""
import unittest
from datetime import date
from unittest.mock import patch
import pandas as pd
import send_spy_ma_telegram as bot

D = date(2026, 12, 22)

def frame(rows, adj=1.0, pending=None):
    idx = pd.to_datetime([r[0] for r in rows]); raw = [float(r[1]) for r in rows]
    f = pd.DataFrame({"Close": [r * adj for r in raw], "RawClose": raw, "Dividends": 0.0}, index=idx)
    f.attrs["pending_dividends"] = pending or {}
    return f

class LateDailyRow(unittest.TestCase):
    def run_fill(self, f, close):
        with patch.object(bot, "fetch_yahoo_regular_close", return_value=close):
            return bot.ensure_session_close(f, "SPY", D)

    def test_blank_row_filled_with_official_close(self):
        f = frame([("2026-12-18", 727.39), ("2026-12-21", 731.48)])
        out = self.run_fill(f, 728.70)
        self.assertEqual(list(out.loc["2026-12-22", ["Close", "RawClose", "Dividends"]]), [728.70, 728.70, 0.0])
        self.assertEqual(out.loc["2026-12-21", "Close"], 731.48)
        self.assertEqual(len(f), 2)  # caller's frame untouched

    def test_dividend_not_yet_applied_scales_history(self):
        out = self.run_fill(frame([("2026-12-18", 100), ("2026-12-21", 100)], pending={"2026-12-22": 2.0}), 98.0)
        self.assertAlmostEqual(out.loc["2026-12-21", "Close"], 98.0)
        self.assertEqual(out.loc["2026-12-21", "RawClose"], 100.0)
        self.assertEqual(out.loc["2026-12-22", "Dividends"], 2.0)

    def test_dividend_already_applied_is_not_applied_twice(self):
        out = self.run_fill(frame([("2026-12-18", 100), ("2026-12-21", 100)], adj=0.98, pending={"2026-12-22": 2.0}), 98.0)
        self.assertAlmostEqual(out.loc["2026-12-21", "Close"], 98.0)

    def test_gap_before_the_newest_session_still_fails(self):
        with self.assertRaisesRegex(ValueError, "does not reach"):
            self.run_fill(frame([("2026-12-17", 719.14), ("2026-12-18", 727.39)]), 728.70)

    def test_split_like_move_fails(self):
        with self.assertRaisesRegex(ValueError, "split"):
            self.run_fill(frame([("2026-12-18", 727.39), ("2026-12-21", 731.48)]), 91.0)

    def test_unvalidated_quote_still_fails(self):
        with patch.object(bot, "fetch_yahoo_regular_close", side_effect=ValueError("wrong session")):
            with self.assertRaisesRegex(ValueError, "wrong session"):
                bot.ensure_session_close(frame([("2026-12-21", 731.48)]), "SPY", D)

if __name__ == "__main__":
    unittest.main()
