""" Teams: a trainer makes a team and sees who joined it; an athlete joins with the team's code """
from flask import Blueprint, g
from flask_restful import Api, Resource

from api.authorize import token_required
from api.request_body import json_object
from model.odin_team import NAME_MAX, OdinTeam, OdinTeamMember, tidy_code

odin_teams_api = Blueprint('odin_teams_api', __name__, url_prefix='/api/odin')
api = Api(odin_teams_api)


def _mine():
    return OdinTeam.query.filter_by(trainer_id=g.current_user.id).first()


class OdinTeamsAPI:
    """
    Any signed-in account can train one team or join others. A trainer sees only the athletes who
    joined their team with its code, and for each only their name, when they joined, whether they
    have a baseline and when they last ran the demo: never a score.
    """

    class _Team(Resource):
        @token_required()
        def get(self):
            ''' The team this account trains, if any, and the teams it has joined '''
            team = _mine()
            return {'trains': team.read_for_trainer() if team else None,
                    'joined': [row.read_for_athlete() for row in OdinTeamMember.teams_of(g.current_user.id)]}

        @token_required()
        def post(self):
            ''' Makes this account's team: {"name": "Del Norte Football"}. One team an account. '''
            name = json_object().get('name')
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= NAME_MAX:
                return {'message': f'Give the team a name of up to {NAME_MAX} characters.', 'errors': {'name': 'is required'}}, 400
            if _mine() is not None:
                return {'message': 'You already have a team.'}, 409
            return OdinTeam.make(g.current_user.id, name.strip()).read_for_trainer(), 201

        @token_required()
        def delete(self):
            ''' Removes this account's team, and every athlete's place on it '''
            team = _mine()
            if team is None:
                return {'message': 'You have no team.'}, 404
            team.remove()
            return {'trains': None}

    class _Join(Resource):
        @token_required()
        def post(self):
            ''' Joins a team with its code: {"code": "K7QX2M", "agree": true}. The athlete agrees
            that the trainer sees their name, whether they have a baseline and when they last ran the demo. '''
            body = json_object()
            code = tidy_code(body.get('code'))
            if code is None:
                return {'message': 'Enter the six-letter code your trainer gave you.', 'errors': {'code': 'is not a team code'}}, 400
            if body.get('agree') is not True:
                return {'message': 'Agree to what your trainer will see to join.', 'errors': {'agree': 'is required'}}, 400
            team = OdinTeam.query.filter_by(code=code).first()
            if team is None:
                return {'message': 'No team has that code.', 'errors': {'code': 'matches no team'}}, 404
            if team.trainer_id == g.current_user.id:
                return {'message': 'This is your own team.'}, 400
            OdinTeamMember.join(team, g.current_user.id)
            return team.read_for_athlete(), 201

    class _Leave(Resource):
        @token_required()
        def delete(self, team_id):
            ''' Leaves a team this account joined '''
            if not OdinTeamMember.leave(team_id, g.current_user.id):
                return {'message': 'You are not on that team.'}, 404
            return {'left': team_id}

    class _Athlete(Resource):
        @token_required()
        def delete(self, user_id):
            ''' The trainer takes an athlete off their team '''
            team = _mine()
            if team is None or not OdinTeamMember.leave(team.id, user_id):
                return {'message': 'That athlete is not on your team.'}, 404
            return team.read_for_trainer()

    api.add_resource(_Team, '/team')
    api.add_resource(_Join, '/team/join')
    api.add_resource(_Leave, '/team/joined/<int:team_id>')
    api.add_resource(_Athlete, '/team/athletes/<int:user_id>')
