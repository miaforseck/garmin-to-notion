"""Run with: uv run python -m unittest discover tests

The repository's Actions logs are public: health values must never be printed."""
import contextlib
import importlib
import io
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).parent.parent))
records = importlib.import_module('src.workflows.personal-records')
metrics = importlib.import_module('src.workflows.health-metrics')

DBS = SimpleNamespace(personal_records='pr', health_habits='health')
RECORD = {'typeId': 3, 'activityType': 'running', 'value': 1234.5, 'prStartTimeGmtFormatted': '2026-01-02'}


def run_main(workflow, garmin, notion):
    output = io.StringIO()
    with patch.object(workflow, 'get_garmin_client', return_value=(garmin, None)), \
            patch.object(workflow, 'get_notion_client', return_value=(notion, DBS)), \
            contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        workflow.main()
    return output.getvalue()


class LogPrivacyTest(unittest.TestCase):
    def test_records_hide_values_and_errors(self):
        garmin, notion = MagicMock(), MagicMock()
        garmin.get_personal_record.return_value = [RECORD]
        notion.pages.create.side_effect = notion.pages.update.side_effect = ValueError('FAKE-PRIVATE')
        broken = {'id': 'x', 'properties': {'Value': 'FAKE-PRIVATE'}}
        value, pace = records.format_garmin_value(1234.5, 'Running', 3)
        for by_date, by_name in ((broken, None), (None, broken), (None, None)):
            with self.subTest(by_date=bool(by_date), by_name=bool(by_name)), \
                    patch.object(records, 'get_record_by_date_and_name', return_value=by_date), \
                    patch.object(records, 'get_existing_record', return_value=by_name):
                output = run_main(records, garmin, notion)
                self.assertIn('ValueError', output)
                for private in ('FAKE-PRIVATE', '1234', value, pace):
                    if private:
                        self.assertNotIn(private, output)

    def test_metrics_hide_values_and_errors(self):
        garmin, notion = MagicMock(), MagicMock()
        garmin.get_hrv_data.return_value = {'hrvSummary': {'lastNightAvg': 98765}}
        garmin.get_stress_data.return_value = {'avgStressLevel': 87654}
        garmin.get_body_battery.return_value = [{'bodyBatteryValuesArray': [[0, 76543]]}]
        garmin.get_sleep_data.side_effect = ValueError('FAKE-PRIVATE')
        notion.databases.query.return_value = {'results': [{'id': 'row'}]}
        output = run_main(metrics, garmin, notion)
        notion.pages.update.assert_called_once()
        self.assertIn('Could not fetch sleep score: ValueError', output)
        for private in ('FAKE-PRIVATE', '98765', '87654', '76543'):
            self.assertNotIn(private, output)


if __name__ == '__main__':
    unittest.main()
