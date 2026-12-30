"""Offline updater tests: no XM API calls, no database.

Usage (repo root): python tests/test_update_offline.py
"""
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ingestion"))
from update_database import delete_stale_unknown, transform_daily, transform_monthly


class RelevantRiverTests(unittest.TestCase):
    def test_total_guavio_daily_and_monthly(self):
        def source(values):
            rows = [{"Date": pd.Timestamp(day), "Name": name, "Value": str(gwh * 1_000_000)}
                    for day in ("2026-11-01", "2026-11-02", "2026-11-03") for name, gwh in values.items()
                    if not (day == "2026-11-03" and name == "DESV. CHIVOR")]  # One part missing on day 3.
            return pd.DataFrame(rows)

        raw = {("AporEner", "Rio"): source({"GUAVIO": 3, "DESV. BATATAS": 1, "DESV. CHIVOR": 2, "CHUZA": 9}),
               ("AporEnerMediHist", "Rio"): source({"GUAVIO": 6, "DESV. BATATAS": 2, "DESV. CHIVOR": 4, "CHUZA": 9})}
        daily = transform_daily("inflow_relevant_daily", raw, None)
        self.assertNotIn("CHUZA", set(daily["river"]))
        total = daily.loc[daily["river"].eq("TOTAL GUAVIO")]
        self.assertEqual(total["date"].dt.day.tolist(), [1, 2])
        self.assertEqual(total["inflow_gwh"].tolist(), [6, 6])
        self.assertEqual(total["inflow_ratio"].tolist(), [0.5, 0.5])
        monthly = transform_monthly("inflow_relevant_daily", daily, date(2026, 11, 30)).set_index("river")
        self.assertEqual(monthly.loc["TOTAL GUAVIO", "inflow_gwh"], 12)
        self.assertEqual(monthly.loc["TOTAL GUAVIO", "inflow_ratio"], 0.5)
        self.assertEqual(monthly.loc["TOTAL GUAVIO", "observation_days"], 2)
        self.assertFalse(monthly.loc["TOTAL GUAVIO", "is_complete"])


    def test_river_omitted_by_xm_counts_as_zero(self):
        def source(names, days=("2026-11-01",)):
            return pd.DataFrame([{"Date": pd.Timestamp(day), "Name": name, "Value": "2000000"}
                                 for day in days for name in names])

        parts = ["GUAVIO", "DESV. BATATAS", "DESV. CHIVOR"]
        raw = {("AporEner", "Rio"): source(["GUAVIO", "DESV. CHIVOR"]),
               ("AporEnerMediHist", "Rio"): source(parts, ("2026-11-01", "2026-11-02"))}
        daily = transform_daily("inflow_relevant_daily", raw, None)
        self.assertEqual(set(daily["date"].dt.day), {1})  # Day 2 is not published yet: no zeros invented.
        inflow = daily.set_index("river")["inflow_gwh"]
        self.assertEqual(inflow["DESV. BATATAS"], 0)
        self.assertEqual(inflow["TOTAL GUAVIO"], 4)


class StaleUnknownTests(unittest.TestCase):
    def setUp(self):
        self.conn = MagicMock()
        self.cur = self.conn.cursor.return_value.__enter__.return_value
        self.days = [date(2026, 12, 19), date(2026, 12, 20)]

    def test_deletes_only_dates_without_unknown(self):
        self.cur.fetchall.return_value = [(date(2026, 12, 19),)]
        frame = pd.DataFrame({"date": pd.to_datetime(["2026-12-19", "2026-12-20", "2026-12-20"]),
                              "technology": ["SOLAR", "SOLAR", "UNKNOWN"]})
        removed = delete_stale_unknown(self.conn, "generation_technology_daily", frame, self.days)
        self.assertEqual(removed, [date(2026, 12, 19)])
        self.assertEqual(self.cur.execute.call_args.args[1], ([date(2026, 12, 19)],))

    def test_keeps_unknown_that_is_still_reported(self):
        frame = pd.DataFrame({"date": pd.to_datetime(self.days), "technology": ["UNKNOWN", "UNKNOWN"]})
        self.assertEqual(delete_stale_unknown(self.conn, "generation_technology_daily", frame, self.days), [])
        self.cur.execute.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
