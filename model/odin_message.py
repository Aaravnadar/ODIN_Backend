""" Messages visitors send from the ODIN website's contact form """
import re
import threading
import time
from collections import deque
from datetime import datetime

from __init__ import db
from model.odin_seed import TEXT, checked_value

# What a visitor sends. JSON key (also the column name): (what it holds, max length). All are required.
FIELDS = {
    'name': (TEXT, 100),
    'email': (TEXT, 255),
    'message': (TEXT, 2000),
}

# A message is new until an Admin marks it handled. An Admin can mark it new again.
STATUSES = ('new', 'handled')

# What a message is about, picked on the form: a pilot or trial, a school or team visit, the press,
# or something else. Optional, so a message from an older form, or one saved before topics, has none.
TOPICS = ('pilot', 'visit', 'press', 'other')

# The details a pilot request adds. JSON key: (what it holds, max length). The organization is
# required for a pilot; the rest are optional.
KINDS = ('school', 'college', 'club', 'clinic', 'other')
PILOT_FIELDS = {
    'organization': (TEXT, 120),
    'season': (TEXT, 60),       # when the season starts, in the visitor's words
}
MAX_ATHLETES = 100000

# One address, no spaces, an @ and a dot after it. The mail itself is never sent from here, so this
# only catches a typo; an Admin who answers still reads the address.
EMAIL_PATTERN = re.compile(r'[^@\s]+@[^@\s]+\.[^@\s]+')

# How many messages the form takes from one visitor's address, and from everyone, in a window.
# Kept in this process, like the guest limit in api/authorize.py: it stops one visitor flooding the
# inbox, it does not meter it exactly. The total cap holds even for a visitor who changes address.
PER_ADDRESS = (5, 3600)   # 5 messages an hour from one address
TOTAL = (100, 3600)       # 100 messages an hour in all

_sent = {}
_sent_lock = threading.Lock()


def _within(times, limit, window, now):
    while times and now - times[0] >= window:
        times.popleft()
    return len(times) < limit


def contact_allowed(address, now=None):
    """True when the form may take one more message from this address, and counts it."""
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


def forget_contact_counts():
    """Clears the counts, for a test that sends many messages."""
    with _sent_lock:
        _sent.clear()


def checked_message(body):
    """(values, errors) from what the form sent. errors is None, or {key: problem} for each key
    that cannot be saved, so the form can say what to fix."""
    if not isinstance(body, dict):
        return None, {'body': 'must be a JSON object'}
    errors = {}
    unknown = sorted(set(body) - set(FIELDS) - {'topic'})
    if unknown:
        errors[unknown[0]] = 'is not part of a message'
    values = {}
    topic = body.get('topic')
    if topic is not None and topic not in TOPICS:
        errors['topic'] = f"must be one of {', '.join(TOPICS)}"
    elif topic is not None:
        values['topic'] = topic
    for key, (kind, max_len) in FIELDS.items():
        if body.get(key) is None:
            errors[key] = 'is required'
            continue
        value, problem = checked_value(body[key], kind, max_len)
        if problem:
            errors[key] = problem
        else:
            values[key] = value
    if 'email' in values and not EMAIL_PATTERN.fullmatch(values['email']):
        errors['email'] = 'must be an email address, such as name@example.com'
    return (None, errors) if errors else (values, None)


def checked_pilot(body):
    """(details, errors) for the parts a pilot request adds to a message: the organization
    (required), the kind of organization, about how many athletes and when the season starts.
    body is the whole request. errors is None, or {key: problem}."""
    errors, details = {}, {}
    for key, (kind, max_len) in PILOT_FIELDS.items():
        if body.get(key) in (None, ''):
            if key == 'organization':
                errors[key] = 'is required for a pilot request'
            continue
        value, problem = checked_value(body[key], kind, max_len)
        if problem:
            errors[key] = problem
        else:
            details[key] = value
    if body.get('kind') not in (None, ''):
        if body['kind'] in KINDS:
            details['kind'] = body['kind']
        else:
            errors['kind'] = f"must be one of {', '.join(KINDS)}"
    athletes = body.get('athletes')
    if athletes not in (None, ''):
        if isinstance(athletes, bool) or not isinstance(athletes, int) or not 1 <= athletes <= MAX_ATHLETES:
            errors['athletes'] = f'must be a whole number from 1 to {MAX_ATHLETES}'
        else:
            details['athletes'] = athletes
    return (None, errors) if errors else (details, None)


class OdinMessage(db.Model):
    """
    OdinMessage Model

    One message a visitor sent from the contact page: who sent it, how to answer them, what they
    wrote and when, and whether an Admin has handled it.
    """
    __tablename__ = 'odin_message'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(FIELDS['name'][1]), nullable=False)
    email = db.Column(db.String(FIELDS['email'][1]), nullable=False)
    # Text has no length of its own in the database. checked_message holds it to FIELDS['message'].
    message = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)
    status = db.Column(db.String(20), nullable=False, default='new')
    handled_at = db.Column(db.DateTime, nullable=True)
    # One of TOPICS, or None for a message without one. scripts/db_upgrade.py adds it to an older database.
    topic = db.Column(db.String(20), nullable=True)

    def __init__(self, values):
        for key in FIELDS:
            setattr(self, key, values[key])
        self.topic = values.get('topic')
        self.status = 'new'

    def __repr__(self):
        return f"OdinMessage(id={self.id}, status={self.status})"

    def read(self):
        return {'id': self.id, 'name': self.name, 'email': self.email, 'message': self.message,
                'topic': self.topic, 'created_at': self.created_at.isoformat() + 'Z', 'status': self.status,
                'handled_at': self.handled_at.isoformat() + 'Z' if self.handled_at else None}

    @staticmethod
    def save(values):
        message = OdinMessage(values)
        db.session.add(message)
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        return message

    def mark(self, status):
        """Marks the message new or handled. The caller has checked the status is one of STATUSES."""
        self.status = status
        self.handled_at = datetime.utcnow() if status == 'handled' else None
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        return self

    @staticmethod
    def newest_first():
        return OdinMessage.query.order_by(OdinMessage.created_at.desc(), OdinMessage.id.desc()).all()


def initOdinMessages():
    """Makes the table if the database does not have it yet, for generate_data. An existing database
    gets it from scripts/db_upgrade.py, which creates every table the models have and it does not."""
    db.create_all()
