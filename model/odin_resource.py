""" The links the ODIN website collected from a public page """
# Written with the help of an AI tool (Claude Code).
from __init__ import db
from model.odin_seed import LINK, TEXT, checked_value

TITLE_MAX = 300
URL_MAX = 500


class OdinResource(db.Model):
    """
    OdinResource Model

    One collected item: a headline and the address of the page it leads to. No two items have
    the same address.
    """
    __tablename__ = 'odin_resource'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(TITLE_MAX), nullable=False)
    url = db.Column(db.String(URL_MAX), unique=True, nullable=False)

    def __repr__(self):
        return f"OdinResource(id={self.id}, url={self.url})"

    def read(self):
        return {'id': self.id, 'title': self.title, 'url': self.url}

    @staticmethod
    def newest_first():
        return OdinResource.query.order_by(OdinResource.id.desc()).all()


def save_unique_items(scraped_items):
    """Saves the items the database does not have yet and returns how many it added. An item is
    new when no saved item has its url. An item whose title or url would not fit, or whose url
    is not a full https address, is skipped."""
    added_count = 0
    for item in scraped_items:
        title, title_problem = checked_value(item.get('title'), TEXT, TITLE_MAX)
        url, url_problem = checked_value(item.get('url'), LINK, URL_MAX)
        if title_problem or url_problem:
            continue
        existing = OdinResource.query.filter_by(url=url).first()
        if not existing:
            db.session.add(OdinResource(title=title, url=url))
            # Sent to the database now, so the same url later in this list is found above
            db.session.flush()
            added_count += 1
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return added_count


def initOdinResources():
    """Makes the table if the database does not have it yet, for generate_data. No item is
    seeded: they come from a sync."""
    db.create_all()
