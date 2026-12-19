"""Tests for the admin Inbox's messages and pilot requests (frontend issue #163).

Run:  venv/bin/python -m unittest testing.test_odin_inbox
Each test makes an Admin and a plain account, each signed in to its own test client, and a message
and two pilot requests of its own. Everything it makes is removed again.
"""
import secrets
import unittest
from datetime import date, timedelta

from __init__ import app, db
import main  # noqa: F401 - registers every model and blueprint, so the routes answer
from model.odin_message import OdinMessage
from model.odin_pilot import OdinPilot, build_follow_up_queue
from model.user import User


class Inbox(unittest.TestCase):
    def setUp(self):
        self.ctx = app.app_context()
        self.ctx.push()
        # Cleanups run newest first, so this one, the first, closes the context after the rest
        self.addCleanup(self.ctx.pop)
        # Made here and thrown away with the accounts; never a real password
        password = 'Aa1!' + secrets.token_urlsafe(16)
        self.users, self.clients = {}, {}
        for who, role in (('admin', 'Admin'), ('user', 'User')):
            uid = f'inbox_test_{who}_' + secrets.token_hex(3)
            user = User(name=f'Test {who}', uid=uid, password=password, role=role)
            db.session.add(user)
            db.session.commit()
            # Removed even when a later step of setUp fails
            self.addCleanup(self.remove, user)
            user.activate()
            client = app.test_client()
            self.assertEqual(client.post('/api/authenticate', json={'uid': uid, 'password': password}).status_code, 200)
            self.users[who], self.clients[who] = user, client
        self.message = OdinMessage({'name': 'Inbox Test', 'email': 'inbox@example.org', 'message': 'A test message.'})
        self.pilot = OdinPilot(organization='Inbox Test High', name='Inbox Test', email='inbox@example.org',
                               message='A test pilot.', kind='school', athletes=40, season='August')
        self.older = OdinPilot(organization='Inbox Test Club', name='Inbox Test', email='inbox@example.org',
                               message='An older pilot.', submitted=date.today() - timedelta(days=5))
        db.session.add_all([self.message, self.pilot, self.older])
        db.session.commit()
        for row in (self.message, self.pilot, self.older):
            self.addCleanup(self.remove, row)

    def remove(self, row):
        db.session.delete(db.session.merge(row))
        db.session.commit()

    # ---------- messages ----------

    def test_an_admin_reads_every_message_with_its_counts(self):
        answer = self.clients['admin'].get('/api/odin/messages')
        self.assertEqual(answer.status_code, 200)
        body = answer.get_json()
        ours = [row for row in body['messages'] if row['id'] == self.message.id]
        self.assertEqual(len(ours), 1)
        self.assertEqual(ours[0]['status'], 'new')
        self.assertEqual(body['new_count'] + body['handled_count'], len(body['messages']))

    def test_an_admin_marks_a_message_handled_and_new_again(self):
        client = self.clients['admin']
        handled = client.put('/api/odin/messages', json={'id': self.message.id, 'status': 'handled'})
        self.assertEqual(handled.status_code, 200, handled.get_json())
        self.assertEqual(handled.get_json()['status'], 'handled')
        self.assertIsNotNone(handled.get_json()['handled_at'])
        again = client.put('/api/odin/messages', json={'id': self.message.id, 'status': 'new'})
        self.assertEqual(again.get_json()['status'], 'new')

    def test_a_bad_mark_is_refused(self):
        client = self.clients['admin']
        self.assertEqual(client.put('/api/odin/messages', json={'id': self.message.id, 'status': 'done'}).status_code, 400)
        self.assertEqual(client.put('/api/odin/messages', json={'id': self.message.id, 'status': 'handled', 'x': 1}).status_code, 400)
        self.assertEqual(client.put('/api/odin/messages', json={'id': 0, 'status': 'handled'}).status_code, 404)

    def test_only_an_admin_reads_or_marks_messages(self):
        self.assertEqual(self.clients['user'].get('/api/odin/messages').status_code, 403)
        self.assertEqual(self.clients['user'].put('/api/odin/messages', json={'id': self.message.id, 'status': 'handled'}).status_code, 403)
        self.assertEqual(app.test_client().get('/api/odin/messages').status_code, 401)

    # ---------- pilot requests ----------

    def test_an_admin_reads_every_request_with_its_details_and_what_needs_attention(self):
        answer = self.clients['admin'].get('/api/odin/pilots')
        self.assertEqual(answer.status_code, 200)
        body = answer.get_json()
        ours = {row['id']: row for row in body['requests'] if row['id'] in (self.pilot.id, self.older.id)}
        self.assertEqual(ours[self.pilot.id]['kind'], 'school')
        self.assertEqual(ours[self.pilot.id]['athletes'], 40)
        self.assertEqual(ours[self.pilot.id]['season'], 'August')
        # Both are new, so both need attention, the older one first
        attention = [rid for rid in body['attention'] if rid in ours]
        self.assertEqual(attention, [self.older.id, self.pilot.id])

    def test_contacting_a_request_needs_a_follow_up_day(self):
        client = self.clients['admin']
        refused = client.put(f'/api/odin/pilots/{self.pilot.id}', json={'status': 'contacted'})
        self.assertEqual(refused.status_code, 400)
        day = (date.today() + timedelta(days=3)).isoformat()
        saved = client.put(f'/api/odin/pilots/{self.pilot.id}', json={'status': 'contacted', 'follow_up': day})
        self.assertEqual(saved.status_code, 200, saved.get_json())
        self.assertEqual((saved.get_json()['status'], saved.get_json()['follow_up']), ('contacted', day))
        # A follow-up day still to come needs no attention yet
        self.assertNotIn(self.pilot.id, client.get('/api/odin/pilots').get_json()['attention'])

    def test_closing_a_request_clears_its_follow_up_and_its_attention(self):
        client = self.clients['admin']
        saved = client.put(f'/api/odin/pilots/{self.older.id}', json={'status': 'closed', 'follow_up': '2026-01-01'})
        self.assertEqual(saved.status_code, 200)
        self.assertEqual((saved.get_json()['status'], saved.get_json()['follow_up']), ('closed', None))
        self.assertNotIn(self.older.id, client.get('/api/odin/pilots').get_json()['attention'])

    def test_a_bad_status_or_a_missing_request_is_refused(self):
        client = self.clients['admin']
        self.assertEqual(client.put(f'/api/odin/pilots/{self.pilot.id}', json={'status': 'won'}).status_code, 400)
        self.assertEqual(client.put('/api/odin/pilots/0', json={'status': 'closed'}).status_code, 404)

    def test_only_an_admin_reads_or_changes_pilot_requests(self):
        self.assertEqual(self.clients['user'].get('/api/odin/pilots').status_code, 403)
        self.assertEqual(self.clients['user'].put(f'/api/odin/pilots/{self.pilot.id}', json={'status': 'closed'}).status_code, 403)
        self.assertEqual(app.test_client().get('/api/odin/pilots').status_code, 401)


class FollowUpQueue(unittest.TestCase):
    Row = type('Row', (), {})

    def row(self, rid, status, submitted, follow_up=None):
        row = self.Row()
        row.id, row.status, row.submitted, row.follow_up = rid, status, submitted, follow_up
        return row

    def test_new_and_due_requests_come_oldest_first_and_the_rest_wait(self):
        today = date(2026, 12, 18)
        rows = [
            self.row(1, 'new', date(2026, 12, 10)),
            self.row(2, 'contacted', date(2026, 12, 1), date(2026, 12, 5)),   # due since the 5th
            self.row(3, 'contacted', date(2026, 12, 1), date(2026, 12, 25)),  # not due yet
            self.row(4, 'closed', date(2026, 11, 1)),
            self.row(5, 'new', date(2026, 12, 15)),
        ]
        self.assertEqual(build_follow_up_queue(rows, today), [2, 1, 5])


if __name__ == '__main__':
    unittest.main()
