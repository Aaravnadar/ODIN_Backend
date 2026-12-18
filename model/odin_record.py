""" ODIN account records: who signed up, and the eye-tracking demo results each account saved """
import math
from datetime import datetime, timedelta

from __init__ import db

# What the demo sends for one run. JSON key: (smallest, largest). Each is a number the page
# measured; the score is worked out here, so every saved score follows the same rule.
MEASURES = {
    'pursuit_on_target': (0, 1),        # share of the follow task the pointer stayed on the moving dot
    'pursuit_error_px': (0, 5000),      # mean distance from the moving dot, in pixels
    'saccade_latency_ms': (0, 10000),   # mean time to reach a target that jumped, in milliseconds
    'saccade_hit_rate': (0, 1),         # share of jumping targets reached in time
    'fixation_drift_px': (0, 5000),     # mean distance from the centre point while holding still
    'duration_s': (0, 3600),            # how long the whole run took, in seconds
}

# A run's overall score falls in one of these bands, highest first. The words for each band are
# the page's own; the backend sends only the band's name.
BANDS = (('steady', 75), ('mixed', 50), ('uneven', 0))

# The most runs one account keeps. The oldest goes when a new one would pass it.
MAX_RUNS_PER_ACCOUNT = 200


def _clamp(value, low=0.0, high=100.0):
    return max(low, min(high, value))


def scores(measures):
    """Each task's score from 0 to 100, the overall score and its band, from checked measures."""
    pursuit = _clamp(measures['pursuit_on_target'] * 100)
    # A reaction under a quarter of a second scores full marks; each 10 ms more costs a point.
    saccade = _clamp(100 - max(0.0, measures['saccade_latency_ms'] - 250) / 10) * measures['saccade_hit_rate']
    # Each pixel of drift from the centre point costs two points.
    fixation = _clamp(100 - measures['fixation_drift_px'] * 2)
    overall = round((pursuit + saccade + fixation) / 3)
    band = next(name for name, floor in BANDS if overall >= floor)
    return {'pursuit_score': round(pursuit), 'saccade_score': round(saccade),
            'fixation_score': round(fixation), 'score': overall, 'band': band}


def checked_measures(body):
    """(measures, problem) from a run the page sent. Every measure is required and in its range."""
    if not isinstance(body, dict):
        return None, 'the run must be a JSON object'
    unknown = sorted(set(body) - set(MEASURES))
    if unknown:
        return None, f'a run has no measure named {unknown[0]}'
    measures = {}
    for key, (low, high) in MEASURES.items():
        value = body.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return None, f'{key} must be a number'
        if not low <= value <= high:
            return None, f'{key} must be from {low} to {high}'
        measures[key] = float(value)
    return measures, None


class OdinSignup(db.Model):
    """
    OdinSignup Model

    One row for each account made through sign-up, written the moment the account is created, so
    the site can count how many people have signed up and when. The row keeps the account's id,
    name and role as they were at sign-up, and stays if the account is later removed.
    """
    __tablename__ = 'odin_signup'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=True)
    uid = db.Column(db.String(255), nullable=False)
    name = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False)
    signed_up_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    def read(self):
        return {'id': self.id, 'user_id': self.user_id, 'uid': self.uid, 'name': self.name,
                'role': self.role, 'signed_up_at': self.signed_up_at.isoformat() + 'Z'}

    @staticmethod
    def record(user):
        """Saves the sign-up of this new account. A failure here never stops the sign-up itself:
        it is rolled back and reported, and the account stays made."""
        try:
            db.session.add(OdinSignup(user_id=user.id, uid=user.uid, name=user.name, role=user.role))
            db.session.commit()
            return True
        except Exception as error:  # noqa: BLE001 - counting must not break signing up
            db.session.rollback()
            print(f"Could not record the sign-up of {user.uid}: {error}")
            return False

    @staticmethod
    def summary(days=14, now=None):
        """The total, the count for the last 7 days and one count per day for the last `days` days."""
        now = now or datetime.utcnow()
        first_day = (now - timedelta(days=days - 1)).date()
        recent = OdinSignup.query.filter(OdinSignup.signed_up_at >= datetime.combine(first_day, datetime.min.time())).all()
        per_day = {(first_day + timedelta(days=n)).isoformat(): 0 for n in range(days)}
        for row in recent:
            key = row.signed_up_at.date().isoformat()
            if key in per_day:
                per_day[key] += 1
        week_start = now - timedelta(days=7)
        return {
            'total': OdinSignup.query.count(),
            'last_7_days': sum(1 for row in recent if row.signed_up_at >= week_start),
            'by_day': [{'date': day, 'count': count} for day, count in per_day.items()],
            'latest': [row.read() for row in OdinSignup.query.order_by(OdinSignup.signed_up_at.desc()).limit(10)],
        }


class OdinAssessment(db.Model):
    """
    OdinAssessment Model

    One run of the eye-tracking demo by one account: what the page measured and the scores
    worked out from it. It is a practice simulation in the browser, not a medical test.
    """
    __tablename__ = 'odin_assessment'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    taken_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    measures = db.Column(db.JSON, nullable=False)
    pursuit_score = db.Column(db.Integer, nullable=False)
    saccade_score = db.Column(db.Integer, nullable=False)
    fixation_score = db.Column(db.Integer, nullable=False)
    score = db.Column(db.Integer, nullable=False)
    band = db.Column(db.String(20), nullable=False)

    def __init__(self, user_id, measures):
        self.user_id = user_id
        self.measures = measures
        for key, value in scores(measures).items():
            setattr(self, key, value)

    def read(self):
        return {'id': self.id, 'taken_at': self.taken_at.isoformat() + 'Z', 'measures': self.measures,
                'pursuit_score': self.pursuit_score, 'saccade_score': self.saccade_score,
                'fixation_score': self.fixation_score, 'score': self.score, 'band': self.band}

    @staticmethod
    def save(user_id, measures):
        run = OdinAssessment(user_id, measures)
        db.session.add(run)
        db.session.flush()
        kept = OdinAssessment.query.filter_by(user_id=user_id).order_by(OdinAssessment.taken_at.desc(), OdinAssessment.id.desc())
        for old in kept.offset(MAX_RUNS_PER_ACCOUNT).all():
            # A baseline goes with its run, so the account is never left pointing at a run it no longer has
            OdinBaseline.query.filter_by(assessment_id=old.id).delete()
            db.session.delete(old)
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        return run

    @staticmethod
    def for_user(user_id):
        """The account's runs, newest first."""
        return OdinAssessment.query.filter_by(user_id=user_id).order_by(OdinAssessment.taken_at.desc(), OdinAssessment.id.desc()).all()


class OdinBaseline(db.Model):
    """
    OdinBaseline Model

    The one saved run an account compares its other runs with, the way a concussion check compares
    an athlete with their own healthy baseline. One row an account at most; an account with none has
    no row. Its own table, so the shared users table is unchanged.
    """
    __tablename__ = 'odin_baseline'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, unique=True)
    assessment_id = db.Column(db.Integer, db.ForeignKey('odin_assessment.id', ondelete='CASCADE'), nullable=False)
    set_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    @staticmethod
    def run_id(user_id):
        """The id of the account's baseline run, or None when it has none."""
        row = OdinBaseline.query.filter_by(user_id=user_id).first()
        return row.assessment_id if row else None

    @staticmethod
    def choose(user_id, assessment_id):
        """Makes one of the account's own runs its baseline, in place of any it had. None when the
        account has no run with that id."""
        run = db.session.get(OdinAssessment, assessment_id)
        if run is None or run.user_id != user_id:
            return None
        row = OdinBaseline.query.filter_by(user_id=user_id).first()
        if row is None:
            row = OdinBaseline(user_id=user_id, assessment_id=assessment_id)
            db.session.add(row)
        else:
            row.assessment_id, row.set_at = assessment_id, datetime.utcnow()
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        return row

    @staticmethod
    def clear(user_id):
        OdinBaseline.query.filter_by(user_id=user_id).delete()
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise


def initOdinRecords():
    """Makes the tables if the database does not have them yet, for generate_data. Changes
    nothing else. An existing database gets them from scripts/db_upgrade.py, which creates every
    table the models have and the database does not."""
    db.create_all()
