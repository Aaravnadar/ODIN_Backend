"""Tests for the contact form's topic and a pilot request's details (frontend issue #137).

Run:  venv/bin/python -m unittest testing.test_odin_contact_topics
The checks of what the form sends need no database. The request tests send to the app's test client,
with the hourly limit forgotten first, and remove the rows they make again.
"""
import unittest

from __init__ import app, db
import main  # noqa: F401 - registers every model and blueprint, so the routes answer
from model.odin_message import TOPICS, OdinMessage, checked_message, checked_pilot, forget_contact_counts
from model.odin_pilot import OdinPilot

MESSAGE = {'name': 'Test Trainer', 'email': 'trainer@example.org', 'message': 'We would like to try ODIN.'}


class CheckedTopic(unittest.TestCase):
    def test_a_message_without_a_topic_is_still_taken(self):
        values, errors = checked_message(MESSAGE)
        self.assertIsNone(errors)
        self.assertNotIn('topic', values)

    def test_each_topic_is_taken(self):
        for topic in TOPICS:
            values, errors = checked_message({**MESSAGE, 'topic': topic})
            self.assertIsNone(errors, topic)
            self.assertEqual(values['topic'], topic)

    def test_another_topic_is_refused(self):
        _, errors = checked_message({**MESSAGE, 'topic': 'sales'})
        self.assertIn('topic', errors)


class CheckedPilot(unittest.TestCase):
    def test_the_organization_is_required(self):
        _, errors = checked_pilot({})
        self.assertEqual(list(errors), ['organization'])

    def test_every_detail_is_taken_and_tidied(self):
        details, errors = checked_pilot({'organization': '  Del Norte High  ', 'kind': 'school', 'athletes': 120, 'season': 'August'})
        self.assertIsNone(errors)
        self.assertEqual(details, {'organization': 'Del Norte High', 'kind': 'school', 'athletes': 120, 'season': 'August'})

    def test_empty_optional_details_are_left_out(self):
        details, errors = checked_pilot({'organization': 'A club', 'kind': '', 'athletes': None, 'season': ''})
        self.assertIsNone(errors)
        self.assertEqual(details, {'organization': 'A club'})

    def test_bad_details_are_named(self):
        _, errors = checked_pilot({'organization': 'A club', 'kind': 'gym', 'athletes': 0})
        self.assertEqual(sorted(errors), ['athletes', 'kind'])
        _, errors = checked_pilot({'organization': 'A club', 'athletes': True})
        self.assertIn('athletes', errors)


class ContactRequests(unittest.TestCase):
    def setUp(self):
        self.ctx = app.app_context()
        self.ctx.push()
        self.client = app.test_client()
        forget_contact_counts()
        self.before = ({row.id for row in OdinMessage.query.all()}, {row.id for row in OdinPilot.query.all()})

    def tearDown(self):
        OdinMessage.query.filter(OdinMessage.id.notin_(self.before[0] or {0})).delete(synchronize_session=False)
        OdinPilot.query.filter(OdinPilot.id.notin_(self.before[1] or {0})).delete(synchronize_session=False)
        db.session.commit()
        forget_contact_counts()
        self.ctx.pop()

    def post(self, body):
        return self.client.post('/api/odin/contact', json=body)

    def test_a_pilot_request_saves_the_topic_and_a_pilot_request_with_its_details(self):
        answer = self.post({**MESSAGE, 'topic': 'pilot', 'organization': 'Del Norte High', 'kind': 'school',
                            'athletes': 120, 'season': 'August'})
        self.assertEqual(answer.status_code, 201, answer.get_json())
        message = db.session.get(OdinMessage, answer.get_json()['id'])
        self.assertEqual(message.read()['topic'], 'pilot')
        pilot = OdinPilot.query.filter(OdinPilot.id.notin_(self.before[1] or {0})).one()
        self.assertEqual((pilot.organization, pilot.kind, pilot.athletes, pilot.season), ('Del Norte High', 'school', 120, 'August'))
        self.assertEqual(pilot.read()['status'], 'new')

    def test_a_pilot_request_needs_its_organization(self):
        answer = self.post({**MESSAGE, 'topic': 'pilot'})
        self.assertEqual(answer.status_code, 400)
        self.assertIn('organization', answer.get_json()['errors'])

    def test_another_topic_makes_no_pilot_request_and_takes_no_pilot_details(self):
        self.assertEqual(self.post({**MESSAGE, 'topic': 'press'}).status_code, 201)
        self.assertEqual(OdinPilot.query.filter(OdinPilot.id.notin_(self.before[1] or {0})).count(), 0)
        answer = self.post({**MESSAGE, 'topic': 'press', 'organization': 'A paper'})
        self.assertEqual(answer.status_code, 400)
        self.assertIn('organization', answer.get_json()['errors'])

    def test_a_message_from_an_older_form_still_saves(self):
        answer = self.post(MESSAGE)
        self.assertEqual(answer.status_code, 201)
        self.assertIsNone(db.session.get(OdinMessage, answer.get_json()['id']).read()['topic'])


if __name__ == '__main__':
    unittest.main()
