"""Tests for team codes (frontend issue #143).

Run:  venv/bin/python -m unittest testing.test_odin_teams
Each test makes three accounts (a trainer, an athlete and someone else) signed in to their own test
clients. Everything it makes is removed again.
"""
import secrets
import unittest

from __init__ import app, db
import main  # noqa: F401 - registers every model and blueprint, so the routes answer
from model.odin_record import OdinAssessment
from model.odin_team import CODE_LENGTH, OdinTeam, OdinTeamMember, tidy_code
from model.user import User

MEASURES = {'pursuit_on_target': 0.8, 'pursuit_error_px': 40, 'saccade_latency_ms': 300,
            'saccade_hit_rate': 0.9, 'fixation_drift_px': 12, 'duration_s': 60}


class Teams(unittest.TestCase):
    def setUp(self):
        self.ctx = app.app_context()
        self.ctx.push()
        # Made here and thrown away with the accounts; never a real password
        password = 'Aa1!' + secrets.token_urlsafe(16)
        self.users, self.clients = {}, {}
        for who in ('trainer', 'athlete', 'other'):
            uid = f'team_test_{who}_' + secrets.token_hex(3)
            user = User(name=f'Test {who}', uid=uid, password=password, role='User')
            db.session.add(user)
            db.session.commit()
            user.activate()
            client = app.test_client()
            self.assertEqual(client.post('/api/authenticate', json={'uid': uid, 'password': password}).status_code, 200)
            self.users[who], self.clients[who] = user, client

    def tearDown(self):
        ids = [user.id for user in self.users.values()]
        OdinTeamMember.query.filter(OdinTeamMember.user_id.in_(ids)).delete(synchronize_session=False)
        for team in OdinTeam.query.filter(OdinTeam.trainer_id.in_(ids)).all():
            team.remove()
        OdinAssessment.query.filter(OdinAssessment.user_id.in_(ids)).delete(synchronize_session=False)
        for user in self.users.values():
            db.session.delete(user)
        db.session.commit()
        self.ctx.pop()

    def make_team(self):
        answer = self.clients['trainer'].post('/api/odin/team', json={'name': ' Del Norte Football '})
        self.assertEqual(answer.status_code, 201, answer.get_json())
        return answer.get_json()

    def test_a_code_is_six_readable_letters_and_tidied_as_typed(self):
        code = self.make_team()['code']
        self.assertEqual(len(code), CODE_LENGTH)
        self.assertEqual(tidy_code(f' {code[:3].lower()}-{code[3:]} '), code)
        self.assertIsNone(tidy_code('O0O0O0'))

    def test_a_trainer_has_one_team(self):
        self.assertEqual(self.make_team()['name'], 'Del Norte Football')
        self.assertEqual(self.clients['trainer'].post('/api/odin/team', json={'name': 'Second'}).status_code, 409)

    def test_joining_needs_the_code_and_agreeing_to_what_the_trainer_sees(self):
        code = self.make_team()['code']
        athlete = self.clients['athlete']
        self.assertEqual(athlete.post('/api/odin/team/join', json={'code': code}).status_code, 400)
        self.assertEqual(athlete.post('/api/odin/team/join', json={'code': 'ZZZZZZ', 'agree': True}).status_code, 404)
        answer = athlete.post('/api/odin/team/join', json={'code': code, 'agree': True})
        self.assertEqual(answer.status_code, 201)
        self.assertEqual(answer.get_json()['trainer'], 'Test trainer')
        self.assertEqual([team['name'] for team in athlete.get('/api/odin/team').get_json()['joined']], ['Del Norte Football'])

    def test_a_trainer_sees_only_who_joined_and_never_a_score(self):
        code = self.make_team()['code']
        OdinAssessment.save(self.users['athlete'].id, MEASURES)
        OdinAssessment.save(self.users['other'].id, MEASURES)
        self.clients['athlete'].post('/api/odin/team/join', json={'code': code, 'agree': True})
        team = self.clients['trainer'].get('/api/odin/team').get_json()['trains']
        self.assertEqual([row['name'] for row in team['athletes']], ['Test athlete'])
        row = team['athletes'][0]
        self.assertIsNotNone(row['last_run'])
        self.assertEqual(set(row), {'id', 'name', 'uid', 'joined_at', 'has_baseline', 'last_run'})
        self.assertNotIn('score', str(team))

    def test_an_athlete_can_leave_and_a_trainer_can_take_one_off(self):
        code = self.make_team()['code']
        for who in ('athlete', 'other'):
            self.clients[who].post('/api/odin/team/join', json={'code': code, 'agree': True})
        team_id = self.clients['trainer'].get('/api/odin/team').get_json()['trains']['id']
        self.assertEqual(self.clients['athlete'].delete(f'/api/odin/team/joined/{team_id}').status_code, 200)
        answer = self.clients['trainer'].delete(f"/api/odin/team/athletes/{self.users['other'].id}")
        self.assertEqual(answer.get_json()['athlete_count'], 0)
        # Someone who is not the trainer cannot take anyone off
        self.assertEqual(self.clients['other'].delete(f"/api/odin/team/athletes/{self.users['athlete'].id}").status_code, 404)

    def test_a_visitor_who_is_not_signed_in_is_refused(self):
        self.assertEqual(app.test_client().get('/api/odin/team').status_code, 401)


if __name__ == '__main__':
    unittest.main()
