"""Run with: uv run python -m unittest discover tests

The repository's Actions logs are public: cycle data must never be printed."""
import contextlib
import importlib
import io
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).parent.parent))
workflow = importlib.import_module('src.workflows.hormonal-phase')


class HormonalPhasePrivacyTest(unittest.TestCase):
    def run_main(self, data, rows):
        garmin, notion = MagicMock(), MagicMock()
        garmin.get_menstrual_data_for_date.return_value = data
        notion.databases.query.return_value = {'results': rows}
        output = io.StringIO()
        with patch.object(workflow, 'get_garmin_client', return_value=(garmin, None)), \
                patch.object(workflow, 'get_notion_client',
                             return_value=(notion, SimpleNamespace(health_habits='health'))), \
                contextlib.redirect_stdout(output):
            workflow.main()
        return notion, output.getvalue()

    def test_updates_notion_without_printing_cycle_data(self):
        data = {'daySummary': {'dayInCycle': 14, 'note': 'FAKE-PRIVATE'}}
        for rows in ([{'id': 'row'}], []):
            with self.subTest(rows=rows):
                notion, output = self.run_main(data, rows)
                for private in ('FAKE-PRIVATE', 'dayInCycle', '14', workflow.PHASE_OVULATORIA):
                    self.assertNotIn(private, output.replace(workflow.datetime.today().date().isoformat(), ''))
                if rows:
                    notion.pages.update.assert_called_once_with(
                        page_id='row', properties={'Hormonal': {'select': {'name': workflow.PHASE_OVULATORIA}}})
                else:
                    notion.pages.update.assert_not_called()

    def test_no_data_changes_nothing(self):
        notion, _ = self.run_main(None, [{'id': 'row'}])
        notion.pages.update.assert_not_called()


if __name__ == '__main__':
    unittest.main()
