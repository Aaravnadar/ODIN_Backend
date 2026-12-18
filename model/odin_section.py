""" ODIN page sections """
import os

from __init__ import db
from model.odin_seed import IMAGE, LINK, NAME_MAX, NAME_RULE, TEXT, checked_value, is_name, load_seed

# The sections each page of the website starts with. They are data, so the wording a new database
# gets never comes from code.
SEED_FILE = os.path.join(os.path.dirname(__file__), "dataconfigs", "odin_pages.json")
# The old seed's words for sections and lists it no longer gives (see the file's _about)
RETIRED_FILE = os.path.join(os.path.dirname(__file__), "dataconfigs", "odin_retired.json")

# The parts a section can have, all optional. JSON key (also the column name): (what it holds, max length)
FIELDS = {
    'kicker': (TEXT, 100),     # the short line above the title
    'title': (TEXT, 255),
    'text': (TEXT, 4000),
    'action': (TEXT, 100),     # the words on the section's button
    'image': (IMAGE, 100),
    'image_alt': (TEXT, 255),  # what the image shows, for a visitor who cannot see it
    'image_link': (LINK, 255), # where the section's image leads, on another site
}

# The parts of one item in a section's list, such as one statistic or one feature. Both are required.
ITEM_FIELDS = {
    'title': (TEXT, 100),
    'text': (TEXT, 500),
}


class OdinSection(db.Model):
    """
    OdinSection Model

    One section of one page of the ODIN Diagnostics website, such as the home page's hero or its
    list of features. The frontend reads a page's sections here instead of keeping a copy.

    Attributes:
        id (db.Column): The primary key.
        page (db.Column): The page the section is on, such as home.
        name (db.Column): The section's name, which no other section of the page has, such as hero.
        position (db.Column): Where the section comes on its page, counting from 0.
        kicker ... image_link (db.Column): One column per key in FIELDS.
        items (db.Column): The section's list, each item holding the keys in ITEM_FIELDS.
    """
    __tablename__ = 'odin_section'
    __table_args__ = (db.UniqueConstraint('page', 'name', name='uq_odin_section_page_name'),)

    id = db.Column(db.Integer, primary_key=True)
    page = db.Column(db.String(NAME_MAX), nullable=False)
    name = db.Column(db.String(NAME_MAX), nullable=False)
    position = db.Column(db.Integer, nullable=False)
    kicker = db.Column(db.String(FIELDS['kicker'][1]), nullable=True)
    title = db.Column(db.String(FIELDS['title'][1]), nullable=True)
    # Text has no length of its own in the database. The seed holds it to FIELDS['text'].
    text = db.Column(db.Text, nullable=True)
    action = db.Column(db.String(FIELDS['action'][1]), nullable=True)
    image = db.Column(db.String(FIELDS['image'][1]), nullable=True)
    image_alt = db.Column(db.String(FIELDS['image_alt'][1]), nullable=True)
    image_link = db.Column(db.String(FIELDS['image_link'][1]), nullable=True)
    items = db.Column(db.JSON, nullable=False)

    # Constructor: takes the page, the place on it, and one section's checked values
    def __init__(self, page, position, values):
        self.page = page
        self.position = position
        self.name = values['name']
        for key in FIELDS:
            setattr(self, key, values[key])
        self.items = values['items']

    def __repr__(self):
        return f"OdinSection(id={self.id}, page={self.page}, name={self.name})"

    # CRUD read: the name, every key in FIELDS (None for a part the section has nothing for) and the items
    def read(self):
        missing = self.missing()
        parts = {key: None if key in missing else getattr(self, key) for key in FIELDS}
        # A link with no image to follow it from is not shown
        if parts['image'] is None:
            parts['image_link'] = None
        return {'name': self.name, **parts, 'items': self.items or []}

    def missing(self):
        """The parts this section has nothing for: NULL, empty or only spaces."""
        return [key for key in FIELDS if not (getattr(self, key) or '').strip()]

    def fill_missing(self, values):
        """Writes the checked values into the parts this section has nothing for, and leaves the
        rest as they are. Returns the keys it filled. The caller commits."""
        missing = self.missing()
        # A description belongs to its own image. When only one of the two is saved, the other is
        # filled only if the file still names the saved image.
        if ('image' in missing) != ('image_alt' in missing) and self.image != values['image']:
            missing = [key for key in missing if key not in ('image', 'image_alt')]
        # So does the place an image leads to. It is filled only for the image the file gives it
        # to: the saved one, or the file's own when the section has none saved.
        shown = values['image'] if 'image' in missing else self.image
        if shown != values['image']:
            missing = [key for key in missing if key != 'image_link']
        filled = [key for key in missing if values[key] is not None]
        for key in filled:
            setattr(self, key, values[key])
        if not self.items and values['items']:
            self.items = values['items']
            filled.append('items')
        return filled

    def checked_changes(self, body):
        """(changes, errors) from an Admin's edit of this section: some of the keys in FIELDS and
        items. Any of them can be cleared with null (items with null or an empty list). The section
        as it would be after the change is held to the seed's rules: an image and its description
        go together, a link needs an image, and something must be left to show. errors is None,
        or {key: problem}."""
        errors = {key: 'is not part of a section' for key in body if key not in FIELDS and key != 'items'}
        changes = {}
        for key, (kind, max_len) in FIELDS.items():
            if key not in body:
                continue
            if body[key] is None:
                changes[key] = None
                continue
            value, problem = checked_value(body[key], kind, max_len)
            if problem:
                errors[key] = problem
            else:
                changes[key] = value
        if 'items' in body:
            if body['items'] is None or body['items'] == []:
                changes['items'] = []
            else:
                items, problem = _checked_items(body['items'])
                if problem:
                    errors['items'] = problem
                else:
                    changes['items'] = items
        if not body:
            errors['body'] = 'give at least one field to change'
        if errors:
            return None, errors
        after = {key: changes.get(key, getattr(self, key)) for key in (*FIELDS, 'items')}
        shown = {key: value for key, value in after.items() if key == 'items' or (value or '').strip()}
        if ('image' in shown) != ('image_alt' in shown):
            errors['image_alt' if 'image' in shown else 'image'] = 'an image and its description go together'
        elif 'image_link' in shown and 'image' not in shown:
            errors['image_link'] = 'needs an image, which is what a visitor follows it from'
        if not (shown.get('title') or shown.get('text') or shown.get('image') or shown.get('items')):
            errors['body'] = 'a section needs a title, text, an image or items'
        return (None, errors) if errors else (changes, None)

    def edit(self, changes):
        """Saves an Admin's checked changes. Unlike the seed, this replaces saved text."""
        for key, value in changes.items():
            setattr(self, key, value)
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        return self

    @staticmethod
    def named(page, name):
        """The section of this page with this name, or None."""
        return OdinSection.query.filter_by(page=page, name=name).first()

    @staticmethod
    def for_page(page):
        """The page's sections in the order the page shows them. Empty for a page with none."""
        return OdinSection.query.filter_by(page=page).order_by(OdinSection.position, OdinSection.id).all()

    @staticmethod
    def validate(inputs):
        """(pages, error) from the seed's JSON, which is {page name: [section, ...]}. Each section
        needs a name of its own on the page, and something to show. A part the model does not have
        is refused, so a misspelled one is not dropped without a word."""
        if not isinstance(inputs, dict) or not inputs:
            return None, "the pages must be a JSON object with at least one page"
        pages = {}
        for page, sections in inputs.items():
            if not is_name(page):
                return None, f"the page name {page!r} {NAME_RULE}"
            if not isinstance(sections, list) or not sections:
                return None, f"{page} must be a list with at least one section"
            checked = []
            for number, section in enumerate(sections, start=1):
                values, problem = _checked_section(section)
                if problem:
                    return None, f"{page} section {number}: {problem}"
                if any(values['name'] == other['name'] for other in checked):
                    return None, f"{page} has two sections named {values['name']}"
                checked.append(values)
            pages[page] = checked
        return pages, None


def _checked_section(section):
    """(values, problem) for one section of the seed: its name, every key in FIELDS and its items."""
    if not isinstance(section, dict):
        return None, "must be a JSON object"
    if section.get('name') is None:
        return None, "name is required"
    if not is_name(section['name']):
        return None, f"name {NAME_RULE}"
    unknown = sorted(set(section) - {'name', 'items', *FIELDS})
    if unknown:
        return None, f"a section has no part named {unknown[0]}"
    values = {'name': section['name']}
    for key, (kind, max_len) in FIELDS.items():
        if section.get(key) is None:
            values[key] = None
            continue
        values[key], problem = checked_value(section[key], kind, max_len)
        if problem:
            return None, f"{key} {problem}"
    if (values['image'] is None) != (values['image_alt'] is None):
        return None, "image needs image_alt, and image_alt needs image"
    if values['image_link'] is not None and values['image'] is None:
        return None, "image_link needs an image, which is what a visitor follows it from"
    values['items'], problem = _checked_items(section.get('items'))
    if problem:
        return None, problem
    if not (values['title'] or values['text'] or values['image'] or values['items']):
        return None, "needs a title, text, an image or items"
    return values, None


def _checked_items(items):
    """(items, problem) for a section's list. A section without one has an empty list."""
    if items is None:
        return [], None
    if not isinstance(items, list) or not items:
        return None, "items must be a list with at least one item, or be left out"
    checked = []
    for number, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            return None, f"item {number} must be a JSON object"
        unknown = sorted(set(item) - set(ITEM_FIELDS))
        if unknown:
            return None, f"item {number}: an item has no part named {unknown[0]}"
        values = {}
        for key, (kind, max_len) in ITEM_FIELDS.items():
            if item.get(key) is None:
                return None, f"item {number}: {key} is required"
            values[key], problem = checked_value(item[key], kind, max_len)
            if problem:
                return None, f"item {number}: {key} {problem}"
        checked.append(values)
    return checked, None


def retire_old_seed(pages, retired):
    """Takes out what an older seed wrote and the seed no longer gives, but only where it is still
    the old seed's text word for word: a section in retired['remove'] is deleted, and a section in
    retired['replace_items'] gets the seed's new list. A section an Admin edited is left as it is.
    pages is the checked seed. The caller commits. Returns what it changed, as page.section (removed)
    or page.section.items (replaced)."""
    changed = []
    for entry in retired.get('remove', []):
        section = OdinSection.named(entry['page'], entry['name'])
        # Only a list was ever seeded for it, so a saved title or text means someone wrote one
        if section is not None and section.items == entry['items'] and len(section.missing()) == len(FIELDS):
            db.session.delete(section)
            changed.append(f"{entry['page']}.{entry['name']}")
    for entry in retired.get('replace_items', []):
        section = OdinSection.named(entry['page'], entry['name'])
        new = next((values['items'] for values in pages.get(entry['page'], []) if values['name'] == entry['name']), None)
        if section is not None and new is not None and section.items == entry['items']:
            section.items = new
            changed.append(f"{entry['page']}.{entry['name']}.items")
    return changed


def initOdinSections(path=SEED_FILE, retired_path=RETIRED_FILE):
    """Seeds the sections in odin_pages.json. First takes out what an older seed wrote and this one
    no longer gives, where nobody has changed it (retire_old_seed). Then adds the sections the
    database does not have, fills the parts a saved section has nothing for, and puts each page in
    the file's order. Saved text is never replaced. All of it is saved, or none. Returns what it
    wrote: page.section for a new or removed section, and page.section.part for a filled part, a
    replaced list or a changed position."""
    pages, error = OdinSection.validate(load_seed(path))
    if error:
        raise ValueError(f"{os.path.basename(path)}: {error}")
    written = retire_old_seed(pages, load_seed(retired_path)) if os.path.exists(retired_path) else []
    # The removed sections are gone before the new ones take their names and places
    db.session.flush()
    for page, sections in pages.items():
        saved = {section.name: section for section in OdinSection.for_page(page)}
        for position, values in enumerate(sections):
            section = saved.get(values['name'])
            if section is None:
                db.session.add(OdinSection(page, position, values))
                written.append(f"{page}.{values['name']}")
                continue
            changed = section.fill_missing(values)
            if section.position != position:
                section.position = position
                changed.append('position')
            written.extend(f"{page}.{section.name}.{key}" for key in changed)
    try:
        db.session.commit()
    except Exception:
        # Whatever uses the session next must not find this seed half done in it
        db.session.rollback()
        raise
    return written
