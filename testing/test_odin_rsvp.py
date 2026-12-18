"""Tests for "I'm going" on events (frontend issue #144).

Run:  venv/bin/python -m unittest testing.test_odin_rsvp
Each test makes an account and three items (an upcoming event, a past event and a news note), then
sends requests to the app's test client. Everything it makes is removed again.
"""
import secrets
import unittest
from datetime import timedelta

from __init__ import app, db
import main  # noqa: F401 - registers every model and blueprint, so the routes answer
from api.odin_updates_api import _today
from model.odin_update import OdinRsvp, OdinUpdate
from model.user import User


class Rsvp(unittest.TestCase):
    def setUp(self):
        self.ctx = app.app_context()
        self.ctx.push()
        # Made here and thrown away with the account; never a real password
        self.password = 'Aa1!' + secrets.token_urlsafe(16)
        uid = 'rsvp_test_' + secrets.token_hex(4)
        self.user = User(name=uid, uid=uid, password=self.password, role='User')
        db.session.add(self.user)
        db.session.commit()
        self.user.activate()
        today = _today()
        self.coming = OdinUpdate.save({'kind': 'event', 'title': 'Demo day', 'day': today + timedelta(days=7)})
        self.past = OdinUpdate.save({'kind': 'event', 'title': 'Old talk', 'day': today - timedelta(days=7)})
        self.note = OdinUpdate.save({'kind': 'news', 'title': 'A note', 'day': today})
        self.client = app.test_client()
        answer = self.client.post('/api/authenticate', json={'uid': uid, 'password': self.password})
        self.assertEqual(answer.status_code, 200)

    def tearDown(self):
        for item in (self.coming, self.past, self.note):
            item.remove()
        OdinRsvp.query.filter_by(user_id=self.user.id).delete()
        db.session.delete(self.user)
        db.session.commit()
        self.ctx.pop()

    def test_going_and_not_going_change_the_count(self):
        path = f'/api/odin/rsvps/{self.coming.id}'
        self.assertEqual(self.client.put(path).get_json(), {'id': self.coming.id, 'going': True, 'count': 1})
        # Saying so twice still counts once
        self.assertEqual(self.client.put(path).get_json()['count'], 1)
        self.assertEqual(self.client.get('/api/odin/rsvps/mine').get_json()['going'], [self.coming.id])
        self.assertEqual(app.test_client().get('/api/odin/rsvps').get_json()['counts'][str(self.coming.id)], 1)
        self.assertEqual(self.client.delete(path).get_json(), {'id': self.coming.id, 'going': False, 'count': 0})
        self.assertNotIn(str(self.coming.id), app.test_client().get('/api/odin/rsvps').get_json()['counts'])

    def test_a_past_event_or_another_kind_cannot_be_gone_to(self):
        self.assertEqual(self.client.put(f'/api/odin/rsvps/{self.past.id}').status_code, 400)
        self.assertEqual(self.client.put(f'/api/odin/rsvps/{self.note.id}').status_code, 400)
        self.assertEqual(self.client.put('/api/odin/rsvps/999999').status_code, 404)

    def test_a_visitor_who_is_not_signed_in_reads_counts_but_cannot_go(self):
        anon = app.test_client()
        self.assertEqual(anon.get('/api/odin/rsvps').status_code, 200)
        self.assertEqual(anon.put(f'/api/odin/rsvps/{self.coming.id}').status_code, 401)
        self.assertEqual(anon.get('/api/odin/rsvps/mine').status_code, 401)

    def test_removing_an_event_removes_its_rsvps(self):
        extra = OdinUpdate.save({'kind': 'event', 'title': 'Extra', 'day': _today() + timedelta(days=3)})
        self.client.put(f'/api/odin/rsvps/{extra.id}')
        extra.remove()
        self.assertEqual(OdinRsvp.query.filter_by(update_id=extra.id).count(), 0)


if __name__ == '__main__':
    unittest.main()
