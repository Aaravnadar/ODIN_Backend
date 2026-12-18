from flask import Blueprint, request
from flask_restful import Api, Resource
from api.authorize import token_required
from api.request_body import json_object
from __init__ import db
from model import account_types
from model.odin_message import STATUSES, OdinMessage, checked_message, checked_pilot, contact_allowed
from model.odin_pilot import OdinPilot

odin_contact_api = Blueprint('odin_contact_api', __name__, url_prefix='/api/odin')
api = Api(odin_contact_api)


def _visitor_address():
    """The visitor's address. On the class server Nginx is the only way in, and it sets X-Real-IP
    to the address it was reached from (nginx_odin_api.conf), so that is the visitor's. On a
    laptop there is no Nginx and the request's own address is the visitor's."""
    return request.headers.get('X-Real-IP') or request.remote_addr or 'unknown'


class OdinContactAPI:
    """
    The contact form. A visitor needs no account to send a message; an Admin reads every message
    and marks each one handled.
    """

    class _Contact(Resource):
        def post(self):
            ''' Saves one message from the contact form: name, email, message and an optional topic.
            A pilot request (topic pilot) also gives the organization and, if the visitor says,
            the kind of organization, about how many athletes and when the season starts, and
            makes a request in the admin page's Pilot requests too. '''
            body = dict(json_object())
            pilot_keys = {'organization', 'kind', 'athletes', 'season'}
            pilot_body = {key: body.pop(key) for key in list(body) if key in pilot_keys}
            values, errors = checked_message(body)
            details = None
            if body.get('topic') == 'pilot':
                details, pilot_errors = checked_pilot(pilot_body)
                if pilot_errors:
                    errors = {**(errors or {}), **pilot_errors}
            elif pilot_body:
                errors = {**(errors or {}), next(iter(sorted(pilot_body))): 'is only for a pilot request'}
            if errors:
                return {'message': 'The message could not be sent. Check the notes beside the fields.', 'errors': errors}, 400
            # Counted only once the message is usable, so a visitor fixing a typo is not held back
            if not contact_allowed(_visitor_address()):
                return {'message': 'Too many messages were sent from here. Try again in an hour, or call or email us.'}, 429, {'Retry-After': '3600'}
            message = OdinMessage.save(values)
            if details is not None:
                pilot = OdinPilot(name=values['name'], email=values['email'], message=values['message'], **details)
                db.session.add(pilot)
                try:
                    db.session.commit()
                except Exception:
                    db.session.rollback()
                    raise
            return {'message': 'Thank you. Your message was sent.', 'id': message.id}, 201

    class _Messages(Resource):
        @token_required(account_types.admin_role())
        def get(self):
            ''' Every message, newest first, and how many are new and handled '''
            messages = [message.read() for message in OdinMessage.newest_first()]
            new = sum(1 for message in messages if message['status'] == 'new')
            return {'new_count': new, 'handled_count': len(messages) - new, 'messages': messages}

        @token_required(account_types.admin_role())
        def put(self):
            ''' Marks one message new or handled: {"id": 3, "status": "handled"} '''
            body = json_object()
            message_id, status = body.get('id'), body.get('status')
            errors = {}
            if isinstance(message_id, bool) or not isinstance(message_id, int):
                errors['id'] = 'must be the number of a message'
            if status not in STATUSES:
                errors['status'] = f"must be one of {', '.join(STATUSES)}"
            unknown = sorted(set(body) - {'id', 'status'})
            if unknown:
                errors[unknown[0]] = 'cannot be changed here'
            if errors:
                return {'message': 'The message could not be updated.', 'errors': errors}, 400
            message = db.session.get(OdinMessage, message_id)
            if message is None:
                return {'message': 'No message has that number.'}, 404
            return message.mark(status).read()

    api.add_resource(_Contact, '/contact')
    api.add_resource(_Messages, '/messages')
