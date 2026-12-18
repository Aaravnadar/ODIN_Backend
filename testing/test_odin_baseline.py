"""Tests for a demo run baseline (frontend issue #142).

Run:  venv/bin/python -m unittest testing.test_odin_baseline
Each test makes two accounts with a few runs through the model, then sends requests to the app's
test client signed in as one of them. Everything it makes is removed again.
"""
import secrets
import unittest

from __init__ import app, db
import main  # noqa: F401 - registers every model and blueprint, so the routes answer
from model.odin_record import OdinAssessment, OdinBaseline
from model.user import User

MEASURES = {'pursuit_on_target': 0.8, 'pursuit_error_px': 40, 'saccade_latency_ms': 300,
            'saccade_hit_rate': 0.9, 'fixation_drift_px': 12, 'duration_s': 60}


class Baseline(unittest.TestCase):
    def setUp(self):
        self.ctx = app.app_context()
        self.ctx.push()
        self.client = app.test_client()
        self.users = []
        # Made here and thrown away with the account; never a real password
        self.password = 'Aa1!' + secrets.token_urlsafe(16)
        for _ in range(2):
            uid = 'baseline_test_' + secrets.token_hex(4)
            user = User(name=uid, uid=uid, password=self.password, role='User')
            db.session.add(user)
            db.session.commit()
            user.activate()
            self.users.append(user)
        self.mine = [OdinAssessment.save(self.users[0].id, MEASURES) for _ in range(2)]
        self.theirs = OdinAssessment.save(self.users[1].id, MEASURES)

    def tearDown(self):
        for user in self.users:
            OdinBaseline.query.filter_by(user_id=user.id).delete()
            OdinAssessment.query.filter_by(user_id=user.id).delete()
            db.session.delete(user)
        db.session.commit()
        self.ctx.pop()

    def signed_in(self, method, path, **kwargs):
        if not getattr(self, 'signed', False):
            answer = self.client.post('/api/authenticate', json={'uid': self.users[0].uid, 'password': self.password})
            self.assertEqual(answer.status_code, 200, answer.get_data(as_text=True)[:200])
            self.signed = True
        return getattr(self.client, method)(path, **kwargs)

    def test_an_account_starts_with_no_baseline(self):
        self.assertIsNone(OdinBaseline.run_id(self.users[0].id))

    def test_an_account_sets_and_changes_its_baseline_and_only_one_is_kept(self):
        OdinBaseline.choose(self.users[0].id, self.mine[0].id)
        OdinBaseline.choose(self.users[0].id, self.mine[1].id)
        self.assertEqual(OdinBaseline.run_id(self.users[0].id), self.mine[1].id)
        self.assertEqual(OdinBaseline.query.filter_by(user_id=self.users[0].id).count(), 1)

    def test_an_account_cannot_take_another_accounts_run(self):
        self.assertIsNone(OdinBaseline.choose(self.users[0].id, self.theirs.id))
        self.assertIsNone(OdinBaseline.run_id(self.users[0].id))

    def test_clearing_leaves_no_baseline(self):
        OdinBaseline.choose(self.users[0].id, self.mine[0].id)
        OdinBaseline.clear(self.users[0].id)
        self.assertIsNone(OdinBaseline.run_id(self.users[0].id))

    def test_the_endpoints_set_read_and_clear_it(self):
        answer = self.signed_in('put', '/api/odin/baseline', json={'id': self.mine[0].id})
        self.assertEqual(answer.status_code, 200, answer.get_json())
        runs = self.signed_in('get', '/api/odin/assessments').get_json()
        self.assertEqual(runs['baseline_id'], self.mine[0].id)
        self.assertEqual(self.signed_in('put', '/api/odin/baseline', json={'id': self.theirs.id}).status_code, 404)
        self.assertEqual(self.signed_in('put', '/api/odin/baseline', json={'id': 'one'}).status_code, 400)
        self.assertEqual(self.signed_in('delete', '/api/odin/baseline').status_code, 200)
        self.assertIsNone(self.signed_in('get', '/api/odin/assessments').get_json()['baseline_id'])

    def test_a_visitor_who_is_not_signed_in_is_refused(self):
        self.assertEqual(app.test_client().put('/api/odin/baseline', json={'id': self.mine[0].id}).status_code, 401)


if __name__ == '__main__':
    unittest.main()
