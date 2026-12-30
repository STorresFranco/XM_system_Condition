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
from update_database import delete_stale_unknown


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
