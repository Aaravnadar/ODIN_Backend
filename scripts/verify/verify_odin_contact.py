#!/usr/bin/env python3
"""Verify the ODIN contact form end to end: a visitor with no account sends a message, a message
that cannot be saved is refused with what to fix, the form is rate limited, and only an Admin
reads the messages and marks them handled.

Runs the real app against a throwaway SQLite database and checksums the real dev DB
before and after to prove it was never touched.

Usage:  python scripts/verify/verify_odin_contact.py        (from the flask repo root)
Exit:   0 all checks passed, 1 otherwise.
"""
import hashlib, os, secrets, sys, tempfile

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
os.chdir(REPO)
sys.path.insert(0, REPO)
os.environ.setdefault("SECRET_KEY", "verify-odin-contact")

REAL_DB = os.path.join(REPO, "instance", "volumes", "user_management.db")
PASSWORD = "Aa1!" + secrets.token_urlsafe(16)
CONTACT = "/api/odin/contact"
MESSAGES = "/api/odin/messages"
GOOD = {"name": "Ada Lovelace", "email": "ada@example.com", "message": "How do I get a demo for our team?"}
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
    engine = create_engine(f"sqlite:///{os.path.join(tempfile.mkdtemp(prefix='odin-contact-'), 'new.db')}")
    with app.app_context():
        db.engines[None] = engine
    import main as flask_main  # noqa: F401 - registers every model and blueprint
    from model import account_types
    from model.user import User
    from model.odin_message import OdinMessage, PER_ADDRESS, forget_contact_counts
    app.config["TESTING"] = True
    with app.app_context():
        db.create_all()
        check("the database has the odin_message table", "odin_message" in db.inspect(db.engine).get_table_names())

    def account(uid, role):
        with app.app_context():
            db.session.add(User(name=uid, uid=uid, password=PASSWORD, role=role))
            db.session.commit()
            User.query.filter_by(_uid=uid).first().activate()

    def client_for(uid):
        client = app.test_client()
        ok = client.post("/login", data={"username": uid, "password": PASSWORD}).status_code == 302
        return client if ok else None

    def count():
        with app.app_context():
            return OdinMessage.query.count()

    # A visitor sends a message
    anon = app.test_client()
    forget_contact_counts()
    r = anon.post(CONTACT, json=GOOD)
    body = r.get_json() or {}
    check("a visitor with no account sends a message", r.status_code == 201 and isinstance(body.get("id"), int), body)
    check("the answer thanks the visitor", "Thank you" in (body.get("message") or ""), body)
    with app.app_context():
        saved = db.session.get(OdinMessage, body.get("id"))
        check("the message is saved as sent, and is new", saved is not None and saved.name == GOOD["name"]
              and saved.email == GOOD["email"] and saved.message == GOOD["message"] and saved.status == "new"
              and saved.handled_at is None)
    r = anon.post(CONTACT, json={k: f"  {v}  " for k, v in GOOD.items()})
    with app.app_context():
        trimmed = db.session.get(OdinMessage, (r.get_json() or {}).get("id"))
        check("the spaces around each field are taken off", trimmed is not None and trimmed.name == GOOD["name"])

    # A message that cannot be saved
    before = count()
    for label, bad, key in (("no name", {k: v for k, v in GOOD.items() if k != "name"}, "name"),
                            ("a blank message", {**GOOD, "message": "   "}, "message"),
                            ("an email without an @", {**GOOD, "email": "ada.example.com"}, "email"),
                            ("an email with a space", {**GOOD, "email": "ada @example.com"}, "email"),
                            ("a name that is a number", {**GOOD, "name": 7}, "name"),
                            ("a message over 2000 characters", {**GOOD, "message": "x" * 2001}, "message"),
                            ("a part a message does not have", {**GOOD, "status": "handled"}, "status")):
        r = anon.post(CONTACT, json=bad)
        answer = r.get_json() or {}
        check(f"a message with {label} is refused and names the field", r.status_code == 400
              and bool(answer.get("message")) and key in (answer.get("errors") or {}), answer)
    check("a body that is not a JSON object is refused", anon.post(CONTACT, json=[GOOD]).status_code == 400)
    check("refused messages saved nothing", count() == before)

    # The form is rate limited by the visitor's address
    forget_contact_counts()
    limit = PER_ADDRESS[0]
    codes = [anon.post(CONTACT, json=GOOD, headers={"X-Real-IP": "203.0.113.5"}).status_code for _ in range(limit + 1)]
    check(f"one address can send {limit} messages an hour, and the next is refused with 429",
          codes[:limit] == [201] * limit and codes[limit] == 429, codes)
    r = anon.post(CONTACT, json=GOOD, headers={"X-Real-IP": "203.0.113.5"})
    check("the refusal says when to try again", r.headers.get("Retry-After") == "3600" and bool((r.get_json() or {}).get("message")))
    check("another address can still send", anon.post(CONTACT, json=GOOD, headers={"X-Real-IP": "203.0.113.9"}).status_code == 201)
    forget_contact_counts()
    before = count()
    r = anon.post(CONTACT, json={**GOOD, "email": "nope"}, headers={"X-Real-IP": "203.0.113.7"})
    codes = [anon.post(CONTACT, json=GOOD, headers={"X-Real-IP": "203.0.113.7"}).status_code for _ in range(limit)]
    check("a refused message is not counted against the visitor", r.status_code == 400 and codes == [201] * limit, codes)
    forget_contact_counts()

    # Reading and marking messages
    account("zz_user", "User")
    account("zz_admin", account_types.admin_role())
    user, admin = client_for("zz_user"), client_for("zz_admin")
    check("the test accounts can sign in", None not in (user, admin))

    check("a visitor without an account cannot read the messages", anon.get(MESSAGES).status_code == 401)
    check("an account that is not an Admin cannot read the messages", user.get(MESSAGES).status_code == 403)
    r = admin.get(MESSAGES)
    body = r.get_json() or {}
    messages = body.get("messages", [])
    check("an Admin reads every message, newest first", r.status_code == 200 and len(messages) == count()
          and messages == sorted(messages, key=lambda m: (m["created_at"], m["id"]), reverse=True), len(messages))
    check("the counts say how many are new and handled", body.get("new_count") == count() and body.get("handled_count") == 0, body.get("new_count"))
    first = messages[-1]["id"] if messages else None

    check("a visitor cannot mark a message", anon.put(MESSAGES, json={"id": first, "status": "handled"}).status_code == 401)
    check("an account that is not an Admin cannot mark a message", user.put(MESSAGES, json={"id": first, "status": "handled"}).status_code == 403)
    r = admin.put(MESSAGES, json={"id": first, "status": "handled"})
    marked = r.get_json() or {}
    check("an Admin marks a message handled, and gets it back", r.status_code == 200 and marked.get("status") == "handled"
          and bool(marked.get("handled_at")), marked)
    body = admin.get(MESSAGES).get_json() or {}
    check("the counts follow", body.get("handled_count") == 1 and body.get("new_count") == count() - 1)
    r = admin.put(MESSAGES, json={"id": first, "status": "new"})
    check("an Admin can mark it new again, which clears when it was handled", r.status_code == 200
          and (r.get_json() or {}).get("status") == "new" and (r.get_json() or {}).get("handled_at") is None)
    for label, bad, code in (("a status that is not new or handled", {"id": first, "status": "done"}, 400),
                             ("no id", {"status": "handled"}, 400),
                             ("an id that is text", {"id": str(first), "status": "handled"}, 400),
                             ("an id that is true", {"id": True, "status": "handled"}, 400),
                             ("a change to the message itself", {"id": first, "status": "handled", "message": "edited"}, 400),
                             ("an id no message has", {"id": 99999, "status": "handled"}, 404)):
        r = admin.put(MESSAGES, json=bad)
        check(f"marking with {label} is refused with {code}", r.status_code == code and bool((r.get_json() or {}).get("message")), r.get_json())
    with app.app_context():
        check("refused changes changed nothing", db.session.get(OdinMessage, first).status == "new"
              and db.session.get(OdinMessage, first).message == GOOD["message"])

    real_after = sha256(REAL_DB) if os.path.exists(REAL_DB) else None
    check("the real dev database was not touched", real_before == real_after)

    print(f"\n{'ALL PASSED' if not _failures else f'{len(_failures)} FAILED'}")
    return 0 if not _failures else 1


if __name__ == "__main__":
    sys.exit(main())
