""" News and events items an Admin posts on the ODIN website """
# Written with the help of an AI tool (Claude Code).
import re
from datetime import date, datetime

from __init__ import db
from model.odin_seed import LINK, TEXT, checked_value

# What an item is. A visitor picks one of these, or "all".
KINDS = ('event', 'press', 'news')

# The longest title, summary and link an item can have. An article's address can be long, so the
# link gets more room than the site's other links.
TITLE_MAX = 120
SUMMARY_MAX = 300
LINK_MAX = 500

DAY_PATTERN = re.compile(r'\d{4}-\d{2}-\d{2}')


def pick_updates(updates, kind, today):
    """The items to show, in the order a visitor reads them.

    updates: every posted item, oldest date first.
    kind: 'event', 'press', 'news', or 'all' for every kind.
    today: today's date.

    Coming items are first, the soonest at the top. Past items follow, the newest at the top.
    """
    upcoming = []
    past = []

    for item in updates:
        if kind == 'all' or item.kind == kind:
            if item.day >= today:
                upcoming.append(item)
            else:
                past.insert(0, item)

    for item in past:
        upcoming.append(item)

    return upcoming


def checked_update(body):
    """(values, errors) from what the Admin's form sent. errors is None, or {key: problem} for
    each key that cannot be saved, so the form can say what to fix."""
    errors = {}
    values = {}

    unknown = sorted(set(body) - {'kind', 'title', 'day', 'link', 'summary'})
    if unknown:
        errors[unknown[0]] = 'is not part of an item'

    if body.get('kind') in KINDS:
        values['kind'] = body['kind']
    else:
        errors['kind'] = f"must be one of {', '.join(KINDS)}"

    if body.get('title') is None:
        errors['title'] = 'is required'
    else:
        values['title'], problem = checked_value(body['title'], TEXT, TITLE_MAX)
        if problem:
            errors['title'] = problem

    # Only the form's own shape, year-month-day, and a year the database can hold
    try:
        if not DAY_PATTERN.fullmatch(body.get('day')):
            raise ValueError
        values['day'] = date.fromisoformat(body['day'])
        if values['day'].year < 1000:
            raise ValueError
    except (TypeError, ValueError):
        errors['day'] = 'must be a date, such as 2027-01-15'

    # The link and the summary may be left out. An empty box from the form counts as left out.
    for key, what, max_len in (('link', LINK, LINK_MAX), ('summary', TEXT, SUMMARY_MAX)):
        if body.get(key) in (None, ''):
            values[key] = None
            continue
        values[key], problem = checked_value(body[key], what, max_len)
        if problem:
            errors[key] = problem

    return (None, errors) if errors else (values, None)


class OdinUpdate(db.Model):
    """
    OdinUpdate Model

    One item on the News and events page: an event, a press article or a news note, with the day
    it happens or was published, and an optional link and summary.
    """
    __tablename__ = 'odin_update'

    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(10), nullable=False)
    title = db.Column(db.String(TITLE_MAX), nullable=False)
    day = db.Column(db.Date, nullable=False, index=True)
    link = db.Column(db.String(LINK_MAX), nullable=True)
    summary = db.Column(db.String(SUMMARY_MAX), nullable=True)

    def __repr__(self):
        return f"OdinUpdate(id={self.id}, kind={self.kind}, day={self.day})"

    def read(self):
        return {'id': self.id, 'kind': self.kind, 'title': self.title, 'day': self.day.isoformat(),
                'link': self.link, 'summary': self.summary}

    @staticmethod
    def oldest_first():
        return OdinUpdate.query.order_by(OdinUpdate.day, OdinUpdate.id).all()

    @staticmethod
    def save(values):
        item = OdinUpdate(**values)
        db.session.add(item)
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        return item

    def remove(self):
        # Its RSVPs go with it
        OdinRsvp.query.filter_by(update_id=self.id).delete()
        db.session.delete(self)
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise


class OdinRsvp(db.Model):
    """
    OdinRsvp Model

    One account saying it is going to one event on the News and events page. An account says so
    once an event at most, and can take it back.
    """
    __tablename__ = 'odin_rsvp'
    __table_args__ = (db.UniqueConstraint('update_id', 'user_id', name='odin_rsvp_once'),)

    id = db.Column(db.Integer, primary_key=True)
    update_id = db.Column(db.Integer, db.ForeignKey('odin_update.id', ondelete='CASCADE'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    @staticmethod
    def counts():
        """{event id: how many are going}, for every event someone is going to."""
        rows = db.session.query(OdinRsvp.update_id, db.func.count(OdinRsvp.id)).group_by(OdinRsvp.update_id).all()
        return {update_id: count for update_id, count in rows}

    @staticmethod
    def count(update_id):
        return OdinRsvp.query.filter_by(update_id=update_id).count()

    @staticmethod
    def going(user_id):
        """The ids of the events this account is going to."""
        return sorted(row.update_id for row in OdinRsvp.query.filter_by(user_id=user_id).all())

    @staticmethod
    def add(update_id, user_id):
        if OdinRsvp.query.filter_by(update_id=update_id, user_id=user_id).first() is None:
            db.session.add(OdinRsvp(update_id=update_id, user_id=user_id))
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()
                raise

    @staticmethod
    def remove_for(update_id, user_id):
        OdinRsvp.query.filter_by(update_id=update_id, user_id=user_id).delete()
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise


def initOdinUpdates():
    """Makes the tables if the database does not have them yet, for generate_data. An existing
    database gets it from scripts/db_upgrade.py. No item is seeded: the real ones come from ODIN."""
    db.create_all()
