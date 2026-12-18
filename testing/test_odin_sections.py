"""Tests for taking out what an older seed wrote (retire_old_seed), and for the seed's details and
marketing pages (#140, #141).

Run:  venv/bin/python -m unittest testing.test_odin_sections
The retire tests write sections for a page named test_retire to the local database and remove them
again. No real page is touched.
"""
import json
import os
import unittest

from __init__ import app, db
from model.odin_section import RETIRED_FILE, SEED_FILE, OdinSection, retire_old_seed

PAGE = 'test_retire'
OLD = [{'title': '1. Notice', 'text': 'Old words.'}]
NEW = [{'title': 'Notice', 'text': 'New words.'}]


def values(name, items, **parts):
    base = {key: None for key in ('kicker', 'title', 'text', 'action', 'image', 'image_alt', 'image_link')}
    return {'name': name, **base, **parts, 'items': items}


class RetireOldSeed(unittest.TestCase):
    def setUp(self):
        self.ctx = app.app_context()
        self.ctx.push()
        self.tearDown_rows()

    def tearDown(self):
        self.tearDown_rows()
        self.ctx.pop()

    def tearDown_rows(self):
        OdinSection.query.filter_by(page=PAGE).delete()
        db.session.commit()

    def add(self, name, items, **parts):
        db.session.add(OdinSection(PAGE, 0, values(name, items, **parts)))
        db.session.commit()

    def run_retire(self):
        retired = {'remove': [{'page': PAGE, 'name': 'guide', 'items': OLD}],
                   'replace_items': [{'page': PAGE, 'name': 'funnel', 'items': OLD}]}
        pages = {PAGE: [values('funnel', NEW)]}
        changed = retire_old_seed(pages, retired)
        db.session.commit()
        return changed

    def test_the_old_seeds_words_are_taken_out(self):
        self.add('guide', OLD)
        self.add('funnel', OLD, title='From first look to pilot')
        self.assertEqual(self.run_retire(), [f'{PAGE}.guide', f'{PAGE}.funnel.items'])
        self.assertIsNone(OdinSection.named(PAGE, 'guide'))
        self.assertEqual(OdinSection.named(PAGE, 'funnel').items, NEW)
        # The parts it did not replace stay
        self.assertEqual(OdinSection.named(PAGE, 'funnel').title, 'From first look to pilot')

    def test_edited_sections_are_left_as_they_are(self):
        edited = [{'title': 'Notice', 'text': 'An Admin wrote this.'}]
        self.add('guide', edited)
        self.add('funnel', edited)
        self.assertEqual(self.run_retire(), [])
        self.assertEqual(OdinSection.named(PAGE, 'guide').items, edited)
        self.assertEqual(OdinSection.named(PAGE, 'funnel').items, edited)

    def test_a_retired_section_someone_gave_a_title_is_kept(self):
        self.add('guide', OLD, title='Written by an Admin')
        self.assertEqual(self.run_retire(), [])
        self.assertIsNotNone(OdinSection.named(PAGE, 'guide'))

    def test_nothing_to_retire_changes_nothing(self):
        self.assertEqual(self.run_retire(), [])


class SeedWords(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(SEED_FILE, encoding='utf-8') as f:
            cls.seed = json.load(f)
        with open(RETIRED_FILE, encoding='utf-8') as f:
            cls.retired = json.load(f)

    def section(self, page, name):
        return next(s for s in self.seed[page] if s['name'] == name)

    def test_each_marketing_step_has_one_number_and_no_removed_hub(self):
        titles = [item['title'] for item in self.section('marketing', 'funnel')['items']]
        self.assertEqual(titles, ['Notice', 'Learn', 'Try', 'Sign up', 'Talk to us'])
        text = json.dumps(self.seed['marketing']) + json.dumps(self.seed['details'])
        self.assertNotIn('statistics hub', text)

    def test_the_details_page_is_grouped_and_keeps_its_words(self):
        names = [s['name'] for s in self.seed['details']]
        self.assertNotIn('guide', names)
        self.assertEqual(names, ['overview', 'headset', 'offer', 'steps', 'eyes', 'research', 'demo', 'warning',
                                 'data', 'site', 'audience', 'pillars', 'channels', 'funnel', 'metrics'])
        # Every title the old guide had is still on the page, apart from the numbered funnel steps
        # (now named) and the heading that only counted them
        now = json.dumps(self.seed['details'], ensure_ascii=False)
        for item in self.retired['remove'][0]['items']:
            if item['title'].isdigit() or item['title'].startswith('Who the project is for'):
                continue
            self.assertIn(json.dumps(item['title'], ensure_ascii=False), now, item['title'])

    def test_the_retired_words_are_what_the_old_seed_gave(self):
        self.assertEqual([entry['name'] for entry in self.retired['remove']], ['guide'])
        self.assertEqual(self.retired['replace_items'][0]['items'][0]['title'], '1. Notice')
        self.assertTrue(os.path.basename(RETIRED_FILE).endswith('.json'))


if __name__ == '__main__':
    unittest.main()
