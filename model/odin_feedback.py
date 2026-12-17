""" "Was this page helpful?" votes visitors send from the ODIN website's chat """
# Written with the help of an AI tool.
import threading
import time
from collections import deque
from datetime import datetime

from __init__ import db

# The longest note a vote may have
NOTE_MAX = 500
# A page whose share of helpful votes is under this many percent is marked as needing work
LIMIT = 50

# How many votes one visitor's address, and everyone, may send in a window. Kept in this process,
# like the contact form's limit (model/odin_message.py).
PER_ADDRESS = (10, 3600)   # 10 votes an hour from one address
TOTAL = (300, 3600)        # 300 votes an hour in all

_sent = {}
_sent_lock = threading.Lock()


def _within(times, limit, window, now):
    while times and now - times[0] >= window:
        times.popleft()
    return len(times) < limit


def feedback_allowed(address, now=None):
    """True when one more vote may come from this address, and counts it."""
    now = time.monotonic() if now is None else now
    with _sent_lock:
        mine = _sent.setdefault(address, deque())
        everyone = _sent.setdefault(None, deque())
        if not (_within(mine, *PER_ADDRESS, now) and _within(everyone, *TOTAL, now)):
            return False
        mine.append(now)
        everyone.append(now)
        if len(_sent) > 1000:  # forget addresses that have gone quiet
            for key in [k for k, v in _sent.items() if k is not None and (not v or now - v[-1] >= PER_ADDRESS[1])]:
                del _sent[key]
    return True


def forget_feedback_counts():
    """Clears the counts, for a test that sends many votes."""
    with _sent_lock:
        _sent.clear()


def check_vote(vote, pages):
    """(values, errors) from a vote the chat sent: {"page": "home", "helpful": true, "note": "..."}.
    `pages` is the list of the site's page names. errors is None, or {key: problem} for each key
    that cannot be saved."""
    if not isinstance(vote, dict):
        return None, {'body': 'must be a JSON object'}
    errors = {}
    unknown = sorted(set(vote) - {'page', 'helpful', 'note'})
    if unknown:
        errors[unknown[0]] = 'is not part of a vote'
    known = False
    for page in pages:
        if vote.get('page') == page:
            known = True
    if not known:
        errors['page'] = 'must be the name of a page of the site'
    if not isinstance(vote.get('helpful'), bool):
        errors['helpful'] = 'must be true or false'
    note = vote.get('note')
    if note is not None and not isinstance(note, str):
        errors['note'] = 'must be text'
    elif isinstance(note, str) and len(note.strip()) > NOTE_MAX:
        errors['note'] = f'must be at most {NOTE_MAX} characters'
    if errors:
        return None, errors
    note = note.strip() if isinstance(note, str) else ''
    return {'page': vote['page'], 'helpful': vote['helpful'], 'note': note or None}, None


def summarize_feedback(votes, pages, limit):
    """One line per page, in the order of `pages`: how many votes said it was helpful, how many
    votes it has in all, and its status: "no votes yet", "needs work" (a helpful share under
    `limit` percent) or "fine". `votes` is a list of {"page", "helpful"}."""
    summary = []
    for page in pages:
        yes = 0
        total = 0
        for vote in votes:
            if vote['page'] == page:
                total = total + 1
                if vote['helpful']:
                    yes = yes + 1
        if total == 0:
            status = 'no votes yet'
        else:
            share = yes / total * 100
            if share < limit:
                status = 'needs work'
            else:
                status = 'fine'
        summary.append({'page': page, 'yes': yes, 'total': total, 'status': status})
    return summary


def notes_for_page(votes, page):
    """The notes left with the votes for one page, newest first. `votes` is newest first."""
    notes = []
    for vote in votes:
        if vote['page'] == page and vote['note']:
            notes.append({'helpful': vote['helpful'], 'note': vote['note'], 'created_at': vote['created_at']})
    return notes


class OdinFeedback(db.Model):
    """
    OdinFeedback Model

    One "Was this page helpful?" vote: the page it was about, yes or no, an optional note and when
    it was sent. No name, email or address is kept.
    """
    __tablename__ = 'odin_feedback'

    id = db.Column(db.Integer, primary_key=True)
    page = db.Column(db.String(40), nullable=False, index=True)
    helpful = db.Column(db.Boolean, nullable=False)
    # Text has no length of its own in the database. check_vote holds it to NOTE_MAX.
    note = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)

    def __init__(self, values):
        self.page = values['page']
        self.helpful = values['helpful']
        self.note = values['note']

    def __repr__(self):
        return f"OdinFeedback(id={self.id}, page={self.page}, helpful={self.helpful})"

    def read(self):
        return {'id': self.id, 'page': self.page, 'helpful': self.helpful, 'note': self.note,
                'created_at': self.created_at.isoformat() + 'Z'}

    @staticmethod
    def save(values):
        vote = OdinFeedback(values)
        db.session.add(vote)
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        return vote

    @staticmethod
    def newest_first():
        return OdinFeedback.query.order_by(OdinFeedback.created_at.desc(), OdinFeedback.id.desc()).all()


def initOdinFeedback():
    """Makes the table if the database does not have it yet, for generate_data. A running server
    also makes it by itself on start (model/odin_ready.py)."""
    db.create_all()
