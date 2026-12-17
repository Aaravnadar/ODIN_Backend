""" The ODIN website's chat: answers about ODIN, and the "Was this page helpful?" votes sent from it """
# Written with the help of an AI tool.
from flask import Blueprint, request
from flask_restful import Api, Resource

from api.authorize import token_required
from api.request_body import json_object
from model import account_types
from model.odin_chat import CHAT, QUESTION_MAX, chat_allowed, filled, find_answer
from model.odin_feedback import LIMIT, OdinFeedback, check_vote, feedback_allowed, notes_for_page, summarize_feedback
from model.odin_page import OdinPage
from model.odin_site import OdinSite

odin_chat_api = Blueprint('odin_chat_api', __name__, url_prefix='/api/odin')
api = Api(odin_chat_api)


def _visitor_address():
    """The visitor's address, read the same way as the contact form's (api/odin_contact_api.py)."""
    return request.headers.get('X-Real-IP') or request.remote_addr or 'unknown'


def _page_names():
    return [page.name for page in OdinPage.listed()]


def _link(name):
    """The page an answer points to, with its title, or None when the site has no such page."""
    page = OdinPage.named(name) if name else None
    return {'name': page.name, 'title': page.title} if page is not None else None


class OdinChatAPI:
    """
    The chat in the corner of every page. Anyone can ask a question and send a vote, with no
    account. Only an Admin reads the votes.
    """

    class _Chat(Resource):
        def get(self):
            ''' The chat's greeting and the questions it suggests '''
            return {'greeting': CHAT['greeting'], 'suggestions': CHAT['suggestions']}

        def post(self):
            ''' The answer to one question about ODIN: {"question": "Is ODIN FDA approved?"} '''
            body = json_object()
            question = body.get('question')
            unknown = sorted(set(body) - {'question'})
            if unknown:
                return {'message': 'The question could not be sent.', 'errors': {unknown[0]: 'is not part of a question'}}, 400
            if not isinstance(question, str) or not question.strip():
                return {'message': 'Type a question first.', 'errors': {'question': 'is required'}}, 400
            if len(question) > QUESTION_MAX:
                return {'message': f'Ask in {QUESTION_MAX} characters or fewer.', 'errors': {'question': f'must be at most {QUESTION_MAX} characters'}}, 400
            if not chat_allowed(_visitor_address()):
                return {'message': 'Too many questions were sent from here. Try again in a few minutes.'}, 429, {'Retry-After': '600'}
            answer = find_answer(question, CHAT['answers'])
            if answer is None:
                return {'answer': CHAT['fallback'], 'topic': None, 'page': None, 'suggestions': CHAT['suggestions']}
            site = OdinSite.current()
            text = filled(answer['text'], site.read() if site is not None else {})
            return {'answer': text, 'topic': answer['name'], 'page': _link(answer.get('page')), 'suggestions': []}

    class _Feedback(Resource):
        def post(self):
            ''' One vote: {"page": "home", "helpful": true, "note": "optional"} '''
            values, errors = check_vote(json_object(), _page_names())
            if errors:
                return {'message': 'The feedback could not be sent.', 'errors': errors}, 400
            # Counted only once the vote is usable, as the contact form does
            if not feedback_allowed(_visitor_address()):
                return {'message': 'Too much feedback was sent from here. Try again in an hour.'}, 429, {'Retry-After': '3600'}
            return {'message': 'Thank you for your feedback.', 'id': OdinFeedback.save(values).id}, 201

        @token_required(account_types.admin_role())
        def get(self):
            ''' Each page with its votes and a status, and every note. ?page=home gives that page's notes only '''
            votes = [vote.read() for vote in OdinFeedback.newest_first()]
            pages = _page_names()
            wanted = request.args.get('page')
            if wanted is not None:
                if wanted not in pages:
                    return {'message': 'No page has that name.'}, 404
                return {'page': wanted, 'notes': notes_for_page(votes, wanted)}
            return {'limit': LIMIT, 'total': len(votes), 'pages': summarize_feedback(votes, pages, LIMIT),
                    'notes': [vote for vote in votes if vote['note']]}

    api.add_resource(_Chat, '/chat')
    api.add_resource(_Feedback, '/feedback')
