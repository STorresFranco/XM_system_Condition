"""API tests with a fake connection: no PostgreSQL needed."""
import os
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import psycopg
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
import main


class ApiTests(unittest.TestCase):
    def setUp(self):
        main.app.dependency_overrides[main.get_connection] = lambda: None
        main.app.dependency_overrides[main.require_api_key] = lambda: None
        self.addCleanup(main.app.dependency_overrides.clear)
        self.client = TestClient(main.app)

    def test_health(self):
        self.assertEqual(self.client.get("/api/v1/health").json(), {"status": "Server is alive!!!"})

    def test_data_has_all_datasets_and_whole_first_month(self):
        with patch.object(main, "fetch_rows", return_value=[{"date": date(2026, 11, 1)}]) as fetch:
            response = self.client.get("/api/v1/data?start=2026-11-15&end=2026-12-10")
        body = response.json()
        self.assertEqual(set(body["daily"]), set(main.DATASETS))
        self.assertEqual(set(body["monthly"]), set(main.DATASETS))
        fetch.assert_any_call(None, "demand", "daily", date(2026, 11, 15), date(2026, 12, 10))
        fetch.assert_any_call(None, "demand", "monthly", date(2026, 11, 1), date(2026, 12, 10))

    def test_api_key_is_required(self):
        del main.app.dependency_overrides[main.require_api_key]
        with patch.object(main, "fetch_rows", return_value=[]), patch.object(main, "fetch_status", return_value=[]):
            for url in ("/api/v1/status", "/api/v1/data?dataset=spot"):
                with patch.dict(os.environ, {"API_KEY": "test-key"}):
                    self.assertEqual(self.client.get(url).status_code, 401)
                    self.assertEqual(self.client.get(url, headers={"X-API-Key": "wrong"}).status_code, 401)
                    self.assertEqual(self.client.get(url, headers={"X-API-Key": "test-key"}).status_code, 200)
                with patch.dict(os.environ, {"API_KEY": ""}):
                    self.assertEqual(self.client.get(url).status_code, 503)

    def test_dataset_filter(self):
        with patch.object(main, "fetch_rows", return_value=[]):
            body = self.client.get("/api/v1/data?dataset=spot&dataset=demand").json()
        self.assertEqual(set(body["daily"]), {"spot", "demand"})

    def test_invalid_input_is_rejected(self):
        for query in ("dataset=nope", "start=2026-12-02&end=2026-12-01", "start=abc"):
            self.assertEqual(self.client.get(f"/api/v1/data?{query}").status_code, 422, query)

    def test_database_error_hides_details(self):
        with patch.object(main, "fetch_rows", side_effect=psycopg.OperationalError("secret host")):
            response = self.client.get("/api/v1/data")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("secret", response.text)


if __name__ == "__main__":
    unittest.main()
