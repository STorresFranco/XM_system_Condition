"""Offline regression test: no XM API calls, no VPN, no database.

Usage (repo root): python tests/test_backfill_offline.py
"""
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ingestion"))
from backfill_xm import XMReader, fetch_window_dates, run


class FakeXM:
    """Small stand-in for pydataxm.ReadDB, with string numeric hours."""

    def __init__(self):
        self.requests = []

    def request_data(self, metric, entity, start, end):
        assert (end - start).days + 1 <= 30
        self.requests.append((metric, entity, start, end))
        if metric == "ListadoRecursos":
            return pd.DataFrame([
                {"Values_Code": "E1", "Values_Name": "GUAVIO", "Values_Type": "HIDRAULICA",
                 "Values_EnerSource": "AGUA", "Values_CompanyCode": "ENDG", "Values_RecType": "GENERADOR"},
                {"Values_Code": "E2", "Values_Name": "OTHER", "Values_Type": "TERMICA",
                 "Values_EnerSource": "GAS", "Values_CompanyCode": "OTH", "Values_RecType": "GENERADOR"},
            ])
        if metric == "ListadoEmbalses":
            return pd.DataFrame([
                {"Values_Code": "GUA", "Values_Name": "GUAVIO", "Values_HydroRegion": "ORIENTE"},
                {"Values_Code": "Q", "Values_Name": "EL QUIMBO", "Values_HydroRegion": "CENTRO"},
            ])
        all_dates = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        result = []
        for d in all_dates:
            if entity == "Sistema":
                rows = [{}]
            elif entity == "Rio":
                rows = [{"Name": "GUAVIO"}, {"Name": "EL QUIMBO"}]
            elif entity == "Embalse":
                rows = [{"Name": "GUAVIO"}, {"Name": "EL QUIMBO"}]
            elif entity == "Recurso":
                rows = [{"Values_code": "E1"}, {"Values_code": "E2"}]
            else:
                raise ValueError(entity)
            for row in rows:
                rec = {"Date": d, **row}
                if metric in {"DemaReal", "PrecBolsNaci", "Gene"}:
                    rec.update({f"Values_Hour{i:02d}": str(10 if metric == "PrecBolsNaci" else 1_000_000)
                                for i in range(1, 25)})
                elif metric == "PorcApor":
                    rec["Value"] = "0.8"
                elif metric == "AporEner":
                    rec["Value"] = "6000000" if entity == "Sistema" else "3000000"
                elif metric == "AporEnerMediHist":
                    rec["Value"] = "12000000" if entity == "Sistema" else "6000000"
                elif metric == "PorcVoluUtilDiar":
                    rec["Value"] = "0.5"
                elif metric == "VoluUtilDiarEner":
                    rec["Value"] = "5000000"
                elif metric == "CapaUtilDiarEner":
                    rec["Value"] = "10000000"
                else:
                    raise ValueError(metric)
                result.append(rec)
        return pd.DataFrame(result)


class BackfillTests(unittest.TestCase):
    def test_window_is_at_most_thirty_inclusive(self):
        windows = list(fetch_window_dates(date(2026, 7, 15), date(2026, 9, 17)))
        self.assertEqual(windows[0], (date(2026, 7, 15), date(2026, 8, 13)))
        for i, (a, b) in enumerate(windows):
            self.assertLessEqual((b-a).days+1, 30)
            if i:
                self.assertEqual((a-windows[i-1][1]).days, 1)
        self.assertEqual(windows[-1][1], date(2026, 9, 17))

    def test_full_pipeline_and_csv_schema_and_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            client = FakeXM()
            reader = XMReader(root / "raw_cache", refresh=False, attempts=1, delay=0, client=client)
            manifest = run(reader, date(2026, 7, 15), date(2026, 9, 17), chunk_days=30, output_dir=root)
            self.assertEqual(len(manifest["tables"]), 22)
            self.assertEqual(len(client.requests), 12 * 3 + 2)
            # Business calculations: 24 hours each 1 million kWh -> 24 GWh per day.
            demand = pd.read_csv(root / "csv/demand_daily.csv")
            self.assertEqual(demand["demand_gwh"].iloc[0], 24.0)
            inflow = pd.read_csv(root / "csv/inflow_system_daily.csv")
            self.assertEqual(inflow["inflow_ratio"].iloc[0], 0.5)
            rivers = pd.read_csv(root / "csv/inflow_relevant_daily.csv")
            self.assertEqual(set(rivers["river"]), {"GUAVIO", "EL QUIMBO"})  # Parts missing: no TOTAL GUAVIO.
            vol = pd.read_csv(root / "csv/volume_system_daily.csv")
            self.assertEqual(vol["partial_volume_gwh"].iloc[0], 10.)
            self.assertEqual(vol["partial_capacity_gwh"].iloc[0], 20.)
            self.assertEqual(vol["partial_ratio"].iloc[0], .5)
            regions = pd.read_csv(root / "csv/volume_region_daily.csv")
            self.assertEqual(regions.shape[0], 130)  # 65 days * 2 regions
            monthly_demand = pd.read_csv(root / "csv/demand_monthly.csv")
            self.assertEqual(monthly_demand["is_complete"].tolist(), [False, True, False])
            self.assertEqual(monthly_demand.loc[1, "demand_gwh"], 31*24)
            month_spot = pd.read_csv(root / "csv/spot_monthly.csv")
            self.assertTrue((month_spot["price_avg"] == 10.).all())
            month_vol = pd.read_csv(root / "csv/volume_region_monthly.csv")
            self.assertEqual(month_vol.loc[month_vol["date"] == "2026-08-01", "as_of_date"].iloc[0], "2026-08-31")
            tech = pd.read_csv(root / "csv/generation_technology_daily.csv")
            self.assertEqual(set(tech["technology"]), {"HIDRAULICA", "TERMICA"})
            relevant = pd.read_csv(root / "csv/generation_relevant_daily.csv")
            self.assertEqual(set(relevant["resource_code"]), {"E1"})
            self.assertTrue((root / "schema.sql").exists())
            self.assertTrue((root / "manifest.json").exists())
            # A rerun with the same cache should require zero further API requests.
            count_before = len(client.requests)
            run(reader, date(2026, 7, 15), date(2026, 9, 17), chunk_days=30, output_dir=root)
            self.assertEqual(len(client.requests), count_before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
