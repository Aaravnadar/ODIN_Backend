"""Tests for the VR news scraper and its no-duplicates save.

Run:  venv/bin/python -m unittest testing.test_odin_resources
No test reads a real website: the parser is given HTML written here. The save tests write two
items with example.org addresses to the local database and remove them again.
"""
import unittest

from __init__ import app, db
from api.odin_scraper import parse_public_items
from model.odin_resource import OdinResource, save_unique_items

PAGE_URL = 'https://example.org/news/'
PAGE = """
<div>
  <h3 class="entry-title"><a href="https://example.org/a">First &amp; best</a></h3>
  <h3 class="entry-title"><a href="/b">  Second  </a></h3>
  <h3 class="entry-title"><a href="https://example.org/a">First again</a></h3>
  <h3 class="entry-title"><a href="mailto:someone@example.org">Write to us</a></h3>
  <h3 class="entry-title">No link here</h3>
  <h3 class="entry-title"><a href="/c"></a></h3>
  <h3 class="other"><a href="/d">Another class</a></h3>
  <h2><a href="/e">Another tag</a></h2>
</div>
"""


class ParsePublicItems(unittest.TestCase):
    def test_keeps_the_title_and_the_full_link(self):
        items = parse_public_items(PAGE, PAGE_URL, 'h3', 'entry-title')
        self.assertEqual(items, [
            {'title': 'First & best', 'url': 'https://example.org/a'},
            {'title': 'Second', 'url': 'https://example.org/b'},
        ])

    def test_without_a_class_takes_every_element_of_the_tag(self):
        urls = [item['url'] for item in parse_public_items(PAGE, PAGE_URL, 'h3')]
        self.assertEqual(urls, ['https://example.org/a', 'https://example.org/b', 'https://example.org/d'])

    def test_a_page_with_no_match_gives_an_empty_list(self):
        self.assertEqual(parse_public_items('<p>Nothing</p>', PAGE_URL, 'h3', 'entry-title'), [])


class SaveUniqueItems(unittest.TestCase):
    ITEMS = [
        {'title': 'Test item one', 'url': 'https://example.org/odin-test-one'},
        {'title': 'Test item two', 'url': 'https://example.org/odin-test-two'},
    ]

    def setUp(self):
        self.context = app.app_context()
        self.context.push()
        OdinResource.__table__.create(db.engine, checkfirst=True)
        self.remove_test_items()

    def tearDown(self):
        self.remove_test_items()
        self.context.pop()

    def remove_test_items(self):
        OdinResource.query.filter(OdinResource.url.like('https://example.org/odin-test-%')).delete(synchronize_session=False)
        db.session.commit()

    def test_a_second_save_adds_nothing(self):
        self.assertEqual(save_unique_items(self.ITEMS), 2)
        self.assertEqual(save_unique_items(self.ITEMS), 0)

    def test_the_same_link_twice_in_one_list_is_saved_once(self):
        self.assertEqual(save_unique_items([self.ITEMS[0], self.ITEMS[0]]), 1)

    def test_an_item_that_is_not_a_full_https_link_is_skipped(self):
        bad = [
            {'title': 'Plain http', 'url': 'http://example.org/odin-test-http'},
            {'title': '', 'url': 'https://example.org/odin-test-blank'},
            {'title': 'x' * 301, 'url': 'https://example.org/odin-test-long'},
        ]
        self.assertEqual(save_unique_items(bad), 0)


if __name__ == '__main__':
    unittest.main()
