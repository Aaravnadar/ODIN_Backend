from datetime import date
from __init__ import db


class OdinPilot(db.Model):
    __tablename__ = 'odin_pilot'
    id = db.Column(db.Integer, primary_key=True)
    organization = db.Column(db.String(120), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(255), nullable=False)
    message = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(12), nullable=False, default='new')
    submitted = db.Column(db.Date, nullable=False, default=date.today)
    follow_up = db.Column(db.Date)
    # What the contact form's pilot fields add, all optional: the kind of organization, about how
    # many athletes, and when the season starts. scripts/db_upgrade.py adds them to an older database.
    kind = db.Column(db.String(20), nullable=True)
    athletes = db.Column(db.Integer, nullable=True)
    season = db.Column(db.String(60), nullable=True)

    def read(self):
        return dict(id=self.id, organization=self.organization, name=self.name, email=self.email,
                    message=self.message, status=self.status, submitted=self.submitted.isoformat(),
                    follow_up=self.follow_up.isoformat() if self.follow_up else None,
                    kind=self.kind, athletes=self.athletes, season=self.season)


def build_follow_up_queue(requests, today):
    """Oldest outstanding action first, using submission day until first contact."""
    queue = []
    for inquiry in requests:
        if inquiry.status == 'new':
            due = inquiry.submitted
        elif inquiry.status == 'contacted' and inquiry.follow_up and inquiry.follow_up <= today:
            due = inquiry.follow_up
        else:
            continue
        queue.append((due, inquiry.id))
    return [request_id for _, request_id in sorted(queue)]
