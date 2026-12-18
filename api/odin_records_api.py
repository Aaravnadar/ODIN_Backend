from flask import Blueprint, g
from flask_restful import Api, Resource
from api.authorize import token_required
from api.request_body import json_object
from model import account_types
from model.odin_record import OdinAssessment, OdinBaseline, OdinSignup, checked_measures
from model.user import User

odin_records_api = Blueprint('odin_records_api', __name__, url_prefix='/api/odin')
api = Api(odin_records_api)


def _account(user):
    """What the admin page shows about an account. Never the password."""
    return {'id': user.id, 'uid': user.uid, 'name': user.name, 'email': user.email, 'role': user.role,
            'school': user.school, 'active': user.active,
            'last_verified': user.last_verified.isoformat() + 'Z' if user.last_verified else None}


class OdinRecordsAPI:
    """
    The eye-tracking demo's saved runs. A signed-in account saves its own runs and reads them
    back; an Admin reads every account, its runs and the sign-up counts.
    """

    class _Assessments(Resource):
        @token_required()
        def get(self):
            ''' The signed-in account's runs, newest first '''
            runs = OdinAssessment.for_user(g.current_user.id)
            return {'uid': g.current_user.uid, 'name': g.current_user.name, 'runs': [run.read() for run in runs],
                    'baseline_id': OdinBaseline.run_id(g.current_user.id)}

        @token_required()
        def post(self):
            ''' Saves one run: the measures the page took. The scores are worked out here. '''
            measures, problem = checked_measures(json_object())
            if problem:
                return {'message': problem}, 400
            return OdinAssessment.save(g.current_user.id, measures).read(), 201

    class _Admin(Resource):
        @token_required(account_types.admin_role())
        def get(self):
            ''' Every account with its runs, and how many people have signed up '''
            signed_up = {row.user_id: row.signed_up_at.isoformat() + 'Z'
                         for row in OdinSignup.query.filter(OdinSignup.user_id.isnot(None)).all()}
            runs_by_user = {}
            for run in OdinAssessment.query.order_by(OdinAssessment.taken_at.desc(), OdinAssessment.id.desc()).all():
                runs_by_user.setdefault(run.user_id, []).append(run.read())
            accounts = []
            for user in User.query.order_by(User.id).all():
                runs = runs_by_user.get(user.id, [])
                accounts.append({**_account(user), 'signed_up_at': signed_up.get(user.id),
                                 'run_count': len(runs), 'latest_score': runs[0]['score'] if runs else None,
                                 'runs': runs})
            total_runs = sum(len(runs) for runs in runs_by_user.values())
            return {'signups': OdinSignup.summary(), 'account_count': len(accounts),
                    'active_count': sum(1 for account in accounts if account['active']),
                    'run_count': total_runs, 'accounts': accounts}

    class _Baseline(Resource):
        @token_required()
        def put(self):
            ''' Makes one of the account's own runs its baseline: {"id": 12}. Changes any it had. '''
            run_id = json_object().get('id')
            if isinstance(run_id, bool) or not isinstance(run_id, int):
                return {'message': 'Choose one of your saved runs.', 'errors': {'id': 'must be the number of a run'}}, 400
            if OdinBaseline.choose(g.current_user.id, run_id) is None:
                return {'message': 'You have no saved run with that number.'}, 404
            return {'baseline_id': run_id}

        @token_required()
        def delete(self):
            ''' Clears the account's baseline '''
            OdinBaseline.clear(g.current_user.id)
            return {'baseline_id': None}

    api.add_resource(_Assessments, '/assessments')
    api.add_resource(_Baseline, '/baseline')
    api.add_resource(_Admin, '/admin')
