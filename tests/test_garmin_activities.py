"""Run with: uv run python -m unittest discover tests"""
import importlib
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))
workflow = importlib.import_module('src.workflows.garmin-activities')


def garmin_activity(name, local):
    start = datetime.fromisoformat(local)
    return {
        'activityName': name,
        'activityType': {'typeKey': 'running'},
        'startTimeLocal': str(start),
        'startTimeGMT': str(start + timedelta(hours=6)),  # CDMX is UTC-6
        'distance': 5000, 'duration': 1800, 'averageSpeed': 2.7,
    }


class FakeNotion:
    """In-memory stand-in for the 'activities' and 'health' databases."""

    def __init__(self, days):
        self.activities = {}
        self.days = {day: list(ids) for day, ids in days.items()}
        self.updates = []
        self.databases = SimpleNamespace(query=self.query)
        self.pages = SimpleNamespace(create=self.create, update=self.update)

    def query(self, database_id, filter):
        if database_id == 'health':
            day = filter['date']['equals']
            if day not in self.days:
                return {'results': []}
            relation = [{'id': i} for i in self.days[day]]
            return {'results': [{'id': day, 'properties': {'Actividades Garmin': {'relation': relation}}}]}

        after, before, _, title = filter['and']
        return {'results': [
            page for page in self.activities.values()
            if page['properties']['Activity Name']['title'][0]['text']['content'] == title['title']['equals']
            and after['date']['on_or_after']
            <= page['properties']['Date']['date']['start'].replace(' ', 'T') + '+00:00'
            <= before['date']['on_or_before']
        ]}

    def create(self, parent, properties, icon=None):
        page = {'id': f"new-{len(self.activities)}", 'properties': properties}
        self.activities[page['id']] = page
        return page

    def update(self, page_id, properties, icon=None):
        self.updates.append(page_id)
        self.days[page_id] = [r['id'] for r in properties['Actividades Garmin']['relation']]


class LinkByLocalDateTest(unittest.TestCase):
    def sync(self, notion, *activities):
        garmin = SimpleNamespace(get_activities=lambda start, limit: list(activities))
        dbs = SimpleNamespace(activities='activities', health_habits='health')
        with (
            patch.object(workflow, 'load_dotenv'),
            patch.object(workflow, 'get_garmin_client', lambda: (garmin, SimpleNamespace(activity_fetch_limit=10))),
            patch.object(workflow, 'get_notion_client', lambda: (notion, dbs)),
            patch('builtins.print'),
        ):
            workflow.main()

    def test_links_to_local_day(self):
        for time in ('23:30', '20:00', '09:00'):
            with self.subTest(time):
                notion = FakeNotion({'2026-03-10': [], '2026-03-11': []})
                self.sync(notion, garmin_activity('Run', f'2026-03-10 {time}'))
                self.assertEqual(notion.days, {'2026-03-10': ['new-0'], '2026-03-11': []})

    def test_second_run_changes_nothing(self):
        notion = FakeNotion({'2026-03-10': [], '2026-03-11': []})
        activities = [garmin_activity('Night', '2026-03-10 23:30'), garmin_activity('Morning', '2026-03-10 09:00')]
        self.sync(notion, *activities)
        updates = list(notion.updates)
        self.sync(notion, *activities)
        self.assertEqual(notion.days, {'2026-03-10': ['new-0', 'new-1'], '2026-03-11': []})
        self.assertEqual(len(notion.activities), 2)
        self.assertEqual(notion.updates, updates)

    def with_old_link(self, days):
        """The activity already exists, linked to the UTC day by the previous version."""
        notion = FakeNotion(days)
        activity = garmin_activity('Night', '2026-03-10 20:00')
        workflow.create_activity(notion, 'activities', activity)
        self.sync(notion, activity)
        return notion

    def test_moves_old_link_and_keeps_other_activities(self):
        notion = self.with_old_link({'2026-03-10': ['a'], '2026-03-11': ['b', 'new-0', 'c']})
        self.assertEqual(notion.days, {'2026-03-10': ['a', 'new-0'], '2026-03-11': ['b', 'c']})
        self.assertEqual(notion.updates, ['2026-03-10', '2026-03-11'])  # link first, then unlink

    def test_finishes_move_interrupted_after_linking(self):
        notion = self.with_old_link({'2026-03-10': ['new-0'], '2026-03-11': ['b', 'new-0']})
        self.assertEqual(notion.days, {'2026-03-10': ['new-0'], '2026-03-11': ['b']})

    def test_keeps_old_link_when_local_day_has_no_row(self):
        notion = self.with_old_link({'2026-03-11': ['b', 'new-0']})
        self.assertEqual(notion.days, {'2026-03-11': ['b', 'new-0']})
        self.assertEqual(notion.updates, [])


if __name__ == '__main__':
    unittest.main()
