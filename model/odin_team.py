""" Teams on the ODIN website: a trainer makes a team and shares its code, and athletes join with it """
import secrets
from datetime import datetime

from __init__ import db
from model.odin_record import OdinAssessment

# The baseline run is its own feature (frontend issue #142). Until that backend change is in, a team
# says nothing about baselines rather than failing.
try:
    from model.odin_record import OdinBaseline
except ImportError:  # pragma: no cover - only on a backend without baselines
    OdinBaseline = None

NAME_MAX = 80

# A code is six letters and digits a person can read out loud: no 0/O or 1/I/L to mix up
CODE_LETTERS = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'
CODE_LENGTH = 6


def new_code():
    """A code no team has yet."""
    while True:
        code = ''.join(secrets.choice(CODE_LETTERS) for _ in range(CODE_LENGTH))
        if OdinTeam.query.filter_by(code=code).first() is None:
            return code


def tidy_code(value):
    """A code as the athlete typed it, in capitals with spaces and dashes taken out, or None."""
    if not isinstance(value, str):
        return None
    code = value.upper().replace(' ', '').replace('-', '')
    return code if len(code) == CODE_LENGTH and all(letter in CODE_LETTERS for letter in code) else None


class OdinTeam(db.Model):
    """
    OdinTeam Model

    One trainer's team: its name and the code athletes join with. An account trains one team at most.
    """
    __tablename__ = 'odin_team'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(NAME_MAX), nullable=False)
    code = db.Column(db.String(CODE_LENGTH), nullable=False, unique=True)
    trainer_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, unique=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    def members(self):
        return OdinTeamMember.query.filter_by(team_id=self.id).order_by(OdinTeamMember.joined_at).all()

    def athletes(self):
        """What the trainer sees about each athlete who joined: their name, when they joined, whether
        they have a baseline and when they last ran the demo. Never their scores."""
        from model.user import User
        rows = []
        for member in self.members():
            user = db.session.get(User, member.user_id)
            if user is None:
                continue
            last = (OdinAssessment.query.filter_by(user_id=user.id)
                    .order_by(OdinAssessment.taken_at.desc()).first())
            rows.append({
                'id': user.id, 'name': user.name, 'uid': user.uid,
                'joined_at': member.joined_at.isoformat() + 'Z',
                'has_baseline': None if OdinBaseline is None else OdinBaseline.run_id(user.id) is not None,
                'last_run': last.taken_at.isoformat() + 'Z' if last else None,
            })
        return rows

    def read_for_trainer(self):
        athletes = self.athletes()
        return {'id': self.id, 'name': self.name, 'code': self.code, 'athletes': athletes,
                'athlete_count': len(athletes),
                'baseline_count': None if OdinBaseline is None else sum(1 for row in athletes if row['has_baseline'])}

    def read_for_athlete(self):
        from model.user import User
        trainer = db.session.get(User, self.trainer_id)
        return {'id': self.id, 'name': self.name, 'trainer': trainer.name if trainer else None}

    @staticmethod
    def make(trainer_id, name):
        team = OdinTeam(name=name, code=new_code(), trainer_id=trainer_id)
        db.session.add(team)
        _commit()
        return team

    def remove(self):
        OdinTeamMember.query.filter_by(team_id=self.id).delete()
        db.session.delete(self)
        _commit()


class OdinTeamMember(db.Model):
    """
    OdinTeamMember Model

    One athlete on one team. The athlete joins with the team's code and agrees to what the trainer
    sees; they can leave at any time, and the trainer can take them off.
    """
    __tablename__ = 'odin_team_member'
    __table_args__ = (db.UniqueConstraint('team_id', 'user_id', name='odin_team_member_once'),)

    id = db.Column(db.Integer, primary_key=True)
    team_id = db.Column(db.Integer, db.ForeignKey('odin_team.id', ondelete='CASCADE'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    joined_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    @staticmethod
    def join(team, user_id):
        if OdinTeamMember.query.filter_by(team_id=team.id, user_id=user_id).first() is None:
            db.session.add(OdinTeamMember(team_id=team.id, user_id=user_id))
            _commit()

    @staticmethod
    def leave(team_id, user_id):
        removed = OdinTeamMember.query.filter_by(team_id=team_id, user_id=user_id).delete()
        _commit()
        return removed > 0

    @staticmethod
    def teams_of(user_id):
        ids = [row.team_id for row in OdinTeamMember.query.filter_by(user_id=user_id).all()]
        return OdinTeam.query.filter(OdinTeam.id.in_(ids)).order_by(OdinTeam.name).all() if ids else []


def _commit():
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise


def initOdinTeams():
    """Makes the tables if the database does not have them yet, for generate_data. An existing
    database gets them from scripts/db_upgrade.py."""
    db.create_all()
