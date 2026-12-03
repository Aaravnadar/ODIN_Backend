#!/usr/bin/env python3
"""Verify that an Admin changes the ODIN website's content end to end: the site basics, a page and
a section, each with PUT, after signing in with the OCS login. Everyone else is refused, an edit
that cannot be saved changes nothing and says what to fix, and the public pages show the change.

Runs the real app against a throwaway SQLite database and checksums the real dev DB
before and after to prove it was never touched.

Usage:  python scripts/verify/verify_odin_admin_edit.py        (from the flask repo root)
Exit:   0 all checks passed, 1 otherwise.
"""
import hashlib, os, secrets, sys, tempfile

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
os.chdir(REPO)
sys.path.insert(0, REPO)
os.environ.setdefault("SECRET_KEY", "verify-odin-admin-edit")

REAL_DB = os.path.join(REPO, "instance", "volumes", "user_management.db")
PASSWORD = "Aa1!" + secrets.token_urlsafe(16)
SITE, PAGE, SECTION = "/api/odin/site", "/api/odin/page", "/api/odin/section"
_failures = []


def check(label, cond, detail=""):
    print(("PASS  " if cond else "FAIL  ") + label + (f"   [{detail}]" if detail and not cond else ""))
    if not cond:
        _failures.append(label)


def sha256(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def main():
    real_before = sha256(REAL_DB) if os.path.exists(REAL_DB) else None

    import __init__ as pkg
    from sqlalchemy import create_engine
    app, db = pkg.app, pkg.db
    engine = create_engine(f"sqlite:///{os.path.join(tempfile.mkdtemp(prefix='odin-admin-edit-'), 'new.db')}")
    with app.app_context():
        db.engines[None] = engine
    import main as flask_main  # noqa: F401 - registers every model and blueprint
    from model import account_types
    from model.user import User
    from model.odin_page import initOdinPages
    from model.odin_section import initOdinSections
    from model.odin_site import initOdinSite
    app.config["TESTING"] = True
    with app.app_context():
        db.create_all()
        initOdinSite(); initOdinPages(); initOdinSections()

    def account(uid, role):
        with app.app_context():
            db.session.add(User(name=uid, uid=uid, password=PASSWORD, role=role))
            db.session.commit()
            User.query.filter_by(_uid=uid).first().activate()

    def client_for(uid):
        client = app.test_client()
        ok = client.post("/login", data={"username": uid, "password": PASSWORD}).status_code == 302
        return client if ok else None

    account("zz_user", "User")
    account("zz_admin", account_types.admin_role())
    anon, user, admin = app.test_client(), client_for("zz_user"), client_for("zz_admin")
    check("the test accounts sign in with the OCS login", None not in (user, admin))

    site_before = anon.get(SITE).get_json()
    home_before = anon.get(f"{PAGE}?name=home").get_json()
    FIRST = home_before["sections"][0]["name"]  # the section the home page opens with
    hero = home_before["sections"][0]
    pages_before = anon.get("/api/odin/pages").get_json()

    # Only an Admin can change content
    for label, client, code in (("a visitor without an account", anon, 401), ("an account that is not an Admin", user, 403)):
        codes = [client.put(SITE, json={"tagline": "x"}).status_code,
                 client.put(f"{PAGE}?name=home", json={"title": "x"}).status_code,
                 client.put(f"{SECTION}?page=home&name={FIRST}", json={"title": "x"}).status_code]
        check(f"{label} cannot change the site, a page or a section ({code})", codes == [code] * 3, codes)
    check("refused edits changed nothing", anon.get(SITE).get_json() == site_before
          and anon.get(f"{PAGE}?name=home").get_json() == home_before)

    # The site basics
    r = admin.put(SITE, json={"tagline": "  A new tagline.  ", "phone": "(858) 555-0100"})
    body = r.get_json() or {}
    check("an Admin changes the site basics and gets them back", r.status_code == 200
          and body.get("tagline") == "A new tagline." and body.get("phone") == "(858) 555-0100", body)
    after = anon.get(SITE).get_json()
    check("the public site basics show the change, and the rest is as it was",
          after["tagline"] == "A new tagline." and {k: v for k, v in after.items() if k not in ("tagline", "phone")}
          == {k: v for k, v in site_before.items() if k not in ("tagline", "phone")})
    for label, bad, key in (("a blank tagline", {"tagline": "  "}, "tagline"),
                            ("a cleared phone", {"phone": None}, "phone"),
                            ("a link that is not https", {"linkedin": "http://example.com"}, "linkedin"),
                            ("an image that is not in odin/images", {"icon": "missing.png"}, "icon"),
                            ("a field the site does not have", {"slogan": "x"}, "slogan"),
                            ("nothing to change", {}, "body")):
        r = admin.put(SITE, json=bad)
        answer = r.get_json() or {}
        check(f"site basics with {label} are refused and name the field", r.status_code == 400
              and key in (answer.get("errors") or {}) and bool(answer.get("message")), answer)
    r = admin.put(SITE, json={"tagline": "Kept?", "phone": ""})
    check("an edit with one bad field saves none of it", r.status_code == 400 and anon.get(SITE).get_json()["tagline"] == "A new tagline.")
    check("a body that is not a JSON object is refused", admin.put(SITE, json=["tagline"]).status_code == 400)

    # A page
    r = admin.put(f"{PAGE}?name=about", json={"title": "About ODIN", "menu": None})
    body = r.get_json() or {}
    check("an Admin changes a page's title and clears its menu words", r.status_code == 200
          and body.get("title") == "About ODIN" and body.get("menu") is None, body)
    about = next(p for p in anon.get("/api/odin/pages").get_json()["pages"] if p["name"] == "about")
    check("the public page list shows the change", about["title"] == "About ODIN" and about["menu"] is None)
    check("the other pages are as they were", [p for p in anon.get("/api/odin/pages").get_json()["pages"] if p["name"] != "about"]
          == [p for p in pages_before["pages"] if p["name"] != "about"])
    for label, url, bad, code in (("a cleared title", f"{PAGE}?name=about", {"title": None}, 400),
                                  ("a title over 100 characters", f"{PAGE}?name=about", {"title": "x" * 101}, 400),
                                  ("a key a page does not have", f"{PAGE}?name=about", {"sections": []}, 400),
                                  ("no page name", PAGE, {"title": "x"}, 400),
                                  ("a page that does not exist", f"{PAGE}?name=missing", {"title": "x"}, 404),
                                  ("a page name in capitals", f"{PAGE}?name=About", {"title": "x"}, 404)):
        r = admin.put(url, json=bad)
        check(f"a page edit with {label} is refused with {code}", r.status_code == code and bool((r.get_json() or {}).get("message")), r.get_json())

    # A section
    r = admin.put(f"{SECTION}?page=home&name={FIRST}", json={"title": "A new hero title", "kicker": None})
    body = r.get_json() or {}
    check("an Admin changes a section and clears a part of it", r.status_code == 200
          and body.get("title") == "A new hero title" and body.get("kicker") is None, body)
    home = anon.get(f"{PAGE}?name=home").get_json()
    new_hero = next(s for s in home["sections"] if s["name"] == FIRST)
    check("the public page shows the change, and the section's other parts are as they were",
          new_hero["title"] == "A new hero title" and {k: v for k, v in new_hero.items() if k not in ("title", "kicker")}
          == {k: v for k, v in hero.items() if k not in ("title", "kicker")})
    # A section with a list and one with an image, from whichever pages have them
    every = [(p["name"], s) for p in pages_before["pages"]
             for s in (anon.get(f"{PAGE}?name={p['name']}").get_json() or {}).get("sections", [])]
    listed_page, listed = next(((p, s) for p, s in every if s["items"]), (None, None))
    pictured_page, pictured = next(((p, s) for p, s in every if s["image"]), (None, None))
    check("the seed has a section with a list and one with an image to test with", listed is not None and pictured is not None)
    items = [{**listed["items"][0], "title": "Changed item"}] + listed["items"][1:]
    r = admin.put(f"{SECTION}?page={listed_page}&name={listed['name']}", json={"items": items})
    check("an Admin changes a section's items", r.status_code == 200 and (r.get_json() or {}).get("items") == items, r.get_json())
    for label, page, name, bad, key, code in (
            ("an image without its description", pictured_page, pictured["name"], {"image_alt": None}, "image_alt", 400),
            ("a link without an image", "home", FIRST, {"image_link": "https://example.com"}, "image_link", 400),
            ("an image that is not in odin/images", "home", FIRST, {"image": "missing.png"}, "image", 400),
            ("an item without text", listed_page, listed["name"], {"items": [{"title": "x"}]}, "items", 400),
            ("a part a section does not have", "home", FIRST, {"subtitle": "x"}, "subtitle", 400),
            ("nothing left to show", "home", FIRST, {k: None for k in ("kicker", "title", "text", "action", "image", "image_alt", "image_link", "items")}, "body", 400)):
        r = admin.put(f"{SECTION}?page={page}&name={name}", json=bad)
        answer = r.get_json() or {}
        check(f"a section edit with {label} is refused and names what to fix", r.status_code == code
              and key in (answer.get("errors") or {}), answer)
    for label, url, code in (("no section name", f"{SECTION}?page=home", 400),
                             ("a section that does not exist", f"{SECTION}?page=home&name=missing", 404),
                             ("a page that does not exist", f"{SECTION}?page=missing&name={FIRST}", 404)):
        r = admin.put(url, json={"title": "x"})
        check(f"a section edit with {label} is refused with {code}", r.status_code == code, r.status_code)
    check("refused section edits changed nothing", next(s for s in anon.get(f"{PAGE}?name=home").get_json()["sections"]
                                                         if s["name"] == FIRST)["title"] == "A new hero title")

    # The seed does not undo an Admin's edit
    with app.app_context():
        initOdinSite(); initOdinPages(); initOdinSections()
    check("running the seed again keeps the Admin's text", anon.get(SITE).get_json()["tagline"] == "A new tagline."
          and next(s for s in anon.get(f"{PAGE}?name=home").get_json()["sections"] if s["name"] == FIRST)["title"] == "A new hero title")

    real_after = sha256(REAL_DB) if os.path.exists(REAL_DB) else None
    check("the real dev database was not touched", real_before == real_after)

    print(f"\n{'ALL PASSED' if not _failures else f'{len(_failures)} FAILED'}")
    return 0 if not _failures else 1


if __name__ == "__main__":
    sys.exit(main())
