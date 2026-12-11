"""Gets an existing database ready for the ODIN pages added after it was built, when the server starts.

Without this, a server that pulls the code needs scripts/db_upgrade.py and then
scripts/init_odin_site.py run by hand before the News page or the VR news page shows anything.
The step here does only what those pages need, and only when it is missing, so it is safe on
every start.
"""
from __init__ import app, db
from model.odin_page import OdinPage, initOdinPages
from model.odin_resource import OdinResource
from model.odin_section import OdinSection, initOdinSections
from model.odin_update import OdinUpdate

# Each page added this way, with the table its items are kept in
ADDED = (('news', OdinUpdate), ('vr_news', OdinResource))


def readyOdinUpdates():
    """Adds each table and page in ADDED when the database has the ODIN pages but not these.
    Returns what it did, as a list of words. A database with no ODIN pages table is left alone:
    scripts/db_init.py builds that one whole. Nothing saved is replaced. A problem is logged and
    the server still starts, so the rest of the site keeps working."""
    done = []
    try:
        tables = db.inspect(db.engine).get_table_names()
    except Exception as error:
        app.logger.warning("The added ODIN pages were not checked: %s", error.__class__.__name__)
        return done
    if OdinPage.__tablename__ not in tables or OdinSection.__tablename__ not in tables:
        return done
    for page, model in ADDED:
        # Each page on its own, so a problem with one does not leave the next one out
        try:
            if model.__tablename__ not in tables:
                model.__table__.create(db.engine, checkfirst=True)
                done.append(f'{page} table')
            if OdinPage.named(page) is None:
                initOdinPages()
                done.append(f'{page} page')
            if not OdinSection.for_page(page):
                initOdinSections()
                done.append(f'{page} sections')
        except Exception as error:
            # Several server workers start at once, so another one may have added the same thing
            # first. That, or any other problem here, must not stop the server.
            db.session.rollback()
            app.logger.warning("The ODIN %s page was not made ready: %s", page, error.__class__.__name__)
    return done
