""" The ODIN website's News and events items """
# Written with the help of an AI tool (Claude Code).
from datetime import datetime
from zoneinfo import ZoneInfo

from flask import Blueprint, g, request
from flask_restful import Api, Resource

from __init__ import db
from api.authorize import token_required
from api.request_body import json_object
from model import account_types
from model.odin_update import KINDS, OdinRsvp, OdinUpdate, checked_update, pick_updates

odin_updates_api = Blueprint('odin_updates_api', __name__, url_prefix='/api/odin')
api = Api(odin_updates_api)

# ODIN is in San Diego, so an event stays "coming" until that day ends there, whatever clock the
# server keeps.
ODIN_TIME = ZoneInfo('America/Los_Angeles')


def _today():
    return datetime.now(ODIN_TIME).date()


class OdinUpdatesAPI:
    """
    News and events. Anyone reads the items; an Admin posts and removes them.
    """

    class _Updates(Resource):
        def get(self):
            ''' The items of one kind, or of every kind: /api/odin/updates?kind=event '''
            kind = request.args.get('kind', 'all')
            if kind != 'all' and kind not in KINDS:
                return {'message': f"kind must be all or one of {', '.join(KINDS)}."}, 400
            today = _today()
            shown = pick_updates(OdinUpdate.oldest_first(), kind, today)
            return {'kind': kind, 'today': today.isoformat(), 'updates': [item.read() for item in shown]}

        @token_required(account_types.admin_role())
        def post(self):
            ''' Posts one item: {"kind": "event", "title": "...", "day": "2027-01-15"} '''
            values, errors = checked_update(json_object())
            if errors:
                return {'message': 'The item could not be posted. Check the notes beside the fields.', 'errors': errors}, 400
            return OdinUpdate.save(values).read(), 201

    class _Update(Resource):
        @token_required(account_types.admin_role())
        def delete(self, update_id):
            ''' Removes one item '''
            item = db.session.get(OdinUpdate, update_id)
            if item is None:
                return {'message': 'No item has that number.'}, 404
            item.remove()
            return {'message': 'The item was removed.', 'id': update_id}

    class _Rsvps(Resource):
        def get(self):
            ''' How many accounts are going to each event: {"counts": {"3": 2}} '''
            return {'counts': {str(update_id): count for update_id, count in OdinRsvp.counts().items()}}

    class _MyRsvps(Resource):
        @token_required()
        def get(self):
            ''' The events the signed-in account is going to: {"going": [3]} '''
            return {'going': OdinRsvp.going(g.current_user.id)}

    class _Rsvp(Resource):
        @staticmethod
        def _upcoming_event(update_id):
            """(event, problem): the event if an account can say it is going, else the answer to give."""
            item = db.session.get(OdinUpdate, update_id)
            if item is None:
                return None, ({'message': 'No item has that number.'}, 404)
            if item.kind != 'event':
                return None, ({'message': 'Only an event can be gone to.'}, 400)
            if item.day < _today():
                return None, ({'message': 'That event is over.'}, 400)
            return item, None

        @token_required()
        def put(self, update_id):
            ''' The signed-in account is going to this upcoming event '''
            item, problem = self._upcoming_event(update_id)
            if problem:
                return problem
            OdinRsvp.add(item.id, g.current_user.id)
            return {'id': item.id, 'going': True, 'count': OdinRsvp.count(item.id)}

        @token_required()
        def delete(self, update_id):
            ''' The signed-in account is no longer going. Works for a past event too, so nothing is stuck. '''
            if db.session.get(OdinUpdate, update_id) is None:
                return {'message': 'No item has that number.'}, 404
            OdinRsvp.remove_for(update_id, g.current_user.id)
            return {'id': update_id, 'going': False, 'count': OdinRsvp.count(update_id)}

    api.add_resource(_Updates, '/updates')
    api.add_resource(_Rsvps, '/rsvps')
    api.add_resource(_MyRsvps, '/rsvps/mine')
    api.add_resource(_Rsvp, '/rsvps/<int:update_id>')
    api.add_resource(_Update, '/updates/<int:update_id>')
