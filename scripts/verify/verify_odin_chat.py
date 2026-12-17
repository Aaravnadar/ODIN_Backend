#!/usr/bin/env python3
"""Verify the ODIN website's chat end to end: /api/odin/chat answers questions about ODIN from
model/dataconfigs/odin_chat.json, /api/odin/feedback takes "Was this page helpful?" votes from
anyone, both are rate limited, only an Admin reads the votes, and a running server makes the
feedback table by itself.

Runs the real app against a throwaway SQLite database and checksums the real dev DB
before and after to prove it was never touched.

Usage:  python scripts/verify/verify_odin_chat.py        (from the flask repo root)
Exit:   0 all checks passed, 1 otherwise.
"""
# Written with the help of an AI tool.
import hashlib, json, os, secrets, sys, tempfile

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
os.chdir(REPO)
sys.path.insert(0, REPO)
os.environ.setdefault("SECRET_KEY", "verify-odin-chat")

REAL_DB = os.path.join(REPO, "instance", "volumes", "user_management.db")
PASSWORD = "Aa1!" + secrets.token_urlsafe(16)
CHAT_URL = "/api/odin/chat"
FEEDBACK = "/api/odin/feedback"
_failures = []

# Questions and the answer each must get. None is the "only about ODIN" reply.
QUESTIONS = (
    ("Is ODIN FDA approved?", "fda"),
    ("Where is ODIN now?", "fda"),
    ("Can ODIN diagnose concussions?", "fda"),
    ("How does it work?", "how"),
    ("Can ODIN detect concussions?", "how"),
    ("Do I have a concussion?", "injury"),
    ("I hit my head and have a headache", "injury"),
    ("Why the eyes?", "eyes"),
    ("Can I try the demo?", "demo"),
    ("Is the headset portable?", "headset"),
    ("Who is on the team?", "team"),
    ("Who is it for?", "audience"),
    ("How can my team get a trial?", "trial"),
    ("What is ODIN?", "odin_company"),
    ("How do I contact you?", "contact"),
    ("How common are concussions?", "statistics"),
    ("Who made this website?", "site"),
    ("What data do you keep about me?", "privacy"),
    ("Are there any events coming up?", "news"),
    ("What's the weather like?", None),
    ("asdf qwerty", None),
)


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
    engine = create_engine(f"sqlite:///{os.path.join(tempfile.mkdtemp(prefix='odin-chat-'), 'new.db')}")
    with app.app_context():
        db.engines[None] = engine
    import main as flask_main  # noqa: F401 - registers every model and blueprint
    from model import account_types
    from model.user import User
    from model.odin_chat import CHAT, PER_ADDRESS as ASK_LIMIT, QUESTION_MAX, _checked, find_answer, forget_chat_counts, split_words
    from model.odin_feedback import NOTE_MAX, PER_ADDRESS as VOTE_LIMIT, OdinFeedback, forget_feedback_counts, summarize_feedback
    from model.odin_page import initOdinPages
    from model.odin_ready import readyOdinUpdates
    from model.odin_section import initOdinSections
    from model.odin_site import initOdinSite
    app.config["TESTING"] = True

    # A database built before the chat: the ODIN pages are there, the feedback table is not
    with app.app_context():
        db.create_all()
        OdinFeedback.__table__.drop(db.engine)
        initOdinSite()
        initOdinPages()
        initOdinSections()
        check("the test database starts without the feedback table", "odin_feedback" not in db.inspect(db.engine).get_table_names())
        done = readyOdinUpdates()
        check("the server's start step makes the feedback table by itself", "odin_feedback" in db.inspect(db.engine).get_table_names()
              and "odin_feedback table" in done, done)
        check("a second start changes nothing", readyOdinUpdates() == [])

    # The words and the answer finder
    check("split_words keeps the words that can match", split_words("Is ODIN FDA approved?") == ["odin", "fda", "approved"],
          split_words("Is ODIN FDA approved?"))
    check("split_words drops what is not a letter or number", split_words("What's the weather???") == ["weather"],
          split_words("What's the weather???"))
    trace = [{"name": "fda", "keywords": ["fda", "cleared", "approved", "approval"]},
             {"name": "demo", "keywords": ["demo", "try", "test", "eye"]},
             {"name": "contact", "keywords": ["contact", "email", "phone", "call"]}]
    check("the CPT trace: 'Is ODIN FDA approved?' picks fda", (find_answer("Is ODIN FDA approved?", trace) or {}).get("name") == "fda")
    check("the CPT trace: 'Can I try the eye test?' picks demo", (find_answer("Can I try the eye test?", trace) or {}).get("name") == "demo")
    check("the CPT trace: 'What's the weather?' picks nothing", find_answer("What's the weather?", trace) is None)
    check("on a tie the answer earlier in the list wins",
          (find_answer("try phone", trace) or {}).get("name") == "demo")
    for bad, why in (({**CHAT, "greeting": ""}, "an empty greeting"),
                     ({**CHAT, "answers": [{**CHAT["answers"][0], "keywords": ["The"]}]}, "a keyword in capitals"),
                     ({**CHAT, "answers": [{**CHAT["answers"][0], "keywords": ["the"]}]}, "a common word as a keyword"),
                     ({**CHAT, "answers": [CHAT["answers"][0], CHAT["answers"][0]]}, "two answers with one name"),
                     ({**CHAT, "answers": [{**CHAT["answers"][0], "colour": "red"}]}, "a key an answer does not have")):
        try:
            _checked(json.loads(json.dumps(bad)))
            check(f"a chat file with {why} is refused", False)
        except ValueError:
            check(f"a chat file with {why} is refused", True)

    anon = app.test_client()
    forget_chat_counts()
    r = anon.get(CHAT_URL)
    body = r.get_json() or {}
    check("a visitor gets the greeting and the suggested questions", r.status_code == 200
          and body.get("greeting") == CHAT["greeting"] and body.get("suggestions") == CHAT["suggestions"], body)

    def ask(question, address="198.51.100.1"):
        return anon.post(CHAT_URL, json={"question": question}, headers={"X-Real-IP": address})

    # Every answer the file has, and the questions it is for
    names = {answer["name"] for answer in CHAT["answers"]}
    for question, topic in QUESTIONS:
        if topic == "odin_company":
            topic = "company"
        forget_chat_counts()
        body = ask(question).get_json() or {}
        check(f"'{question}' gets the {topic or 'only about ODIN'} answer", body.get("topic") == topic, body.get("topic"))
    check("every answer in the file is reached by a question here", names <= {t if t != "odin_company" else "company" for _, t in QUESTIONS}, names)
    for question in CHAT["suggestions"]:
        forget_chat_counts()
        check(f"the suggestion '{question}' picks an answer", (ask(question).get_json() or {}).get("topic") is not None)

    forget_chat_counts()
    body = ask("How do I contact you?").get_json() or {}
    with app.app_context():
        from model.odin_site import OdinSite
        site = OdinSite.current().read()
    check("the contact answer says the site's own phone, email and address", site["phone"] in body.get("answer", "")
          and site["email"] in body["answer"] and site["address"] in body["answer"] and "{" not in body["answer"], body.get("answer"))
    check("an answer links to the page that says more, with its title", (body.get("page") or {}).get("name") == "contact"
          and bool((body.get("page") or {}).get("title")), body.get("page"))
    body = ask("What's the weather like?").get_json() or {}
    check("a question that is not about ODIN gets the fallback and the suggestions", body.get("answer") == CHAT["fallback"]
          and body.get("suggestions") == CHAT["suggestions"] and body.get("page") is None, body)
    body = ask("Do I have a concussion?").get_json() or {}
    check("the injury answer says to see a doctor", "doctor" in body.get("answer", ""), body.get("answer"))

    for label, bad in (("no question", {}), ("an empty question", {"question": "   "}), ("a question that is a number", {"question": 5}),
                       (f"a question over {QUESTION_MAX} characters", {"question": "x" * (QUESTION_MAX + 1)}),
                       ("a key a question does not have", {"question": "hi", "page": "home"})):
        r = anon.post(CHAT_URL, json=bad)
        check(f"{label} is refused with a message", r.status_code == 400 and bool((r.get_json() or {}).get("message")), r.get_json())
    check("a body that is not a JSON object is refused", anon.post(CHAT_URL, json=["hi"]).status_code == 400)

    forget_chat_counts()
    limit = ASK_LIMIT[0]
    codes = [ask("What is ODIN?", "203.0.113.5").status_code for _ in range(limit + 1)]
    check(f"one address can ask {limit} questions in 10 minutes, and the next is refused with 429",
          codes[:limit] == [200] * limit and codes[limit] == 429, codes)
    check("another address can still ask", ask("What is ODIN?", "203.0.113.9").status_code == 200)
    forget_chat_counts()

    # Feedback
    def vote(body, address="198.51.100.2"):
        return anon.post(FEEDBACK, json=body, headers={"X-Real-IP": address})

    def count():
        with app.app_context():
            return OdinFeedback.query.count()

    forget_feedback_counts()
    r = vote({"page": "home", "helpful": True})
    body = r.get_json() or {}
    check("a visitor with no account sends a vote", r.status_code == 201 and isinstance(body.get("id"), int), body)
    check("the answer thanks the visitor", "Thank you" in (body.get("message") or ""), body)
    r = vote({"page": "product", "helpful": False, "note": "  The timeline was hard to read.  "})
    with app.app_context():
        saved = db.session.get(OdinFeedback, (r.get_json() or {}).get("id"))
        check("a vote with a note is saved, the note without its outer spaces", saved is not None and saved.page == "product"
              and saved.helpful is False and saved.note == "The timeline was hard to read.")
    r = vote({"page": "about", "helpful": True, "note": "   "})
    with app.app_context():
        saved = db.session.get(OdinFeedback, (r.get_json() or {}).get("id"))
        check("a blank note is saved as no note", saved is not None and saved.note is None)

    before = count()
    for label, bad, key in (("a page the site does not have", {"page": "nowhere", "helpful": True}, "page"),
                            ("no page", {"helpful": True}, "page"),
                            ("helpful that is not true or false", {"page": "home", "helpful": "yes"}, "helpful"),
                            ("no helpful", {"page": "home"}, "helpful"),
                            ("a note that is not text", {"page": "home", "helpful": True, "note": 5}, "note"),
                            (f"a note over {NOTE_MAX} characters", {"page": "home", "helpful": True, "note": "x" * (NOTE_MAX + 1)}, "note"),
                            ("a name, which a vote never keeps", {"page": "home", "helpful": True, "name": "Ada"}, "name")):
        r = vote(bad)
        answer = r.get_json() or {}
        check(f"a vote with {label} is refused and names the field", r.status_code == 400 and key in (answer.get("errors") or {}), answer)
    check("a body that is not a JSON object is refused", anon.post(FEEDBACK, json=[1]).status_code == 400)
    check("refused votes saved nothing", count() == before)

    forget_feedback_counts()
    limit = VOTE_LIMIT[0]
    codes = [vote({"page": "home", "helpful": True}, "203.0.113.6").status_code for _ in range(limit + 1)]
    check(f"one address can send {limit} votes an hour, and the next is refused with 429",
          codes[:limit] == [201] * limit and codes[limit] == 429, codes)
    check("another address can still vote", vote({"page": "home", "helpful": True}, "203.0.113.8").status_code == 201)
    forget_feedback_counts()

    # The CPT trace for summarize_feedback
    votes = [{"page": "home", "helpful": True}, {"page": "product", "helpful": False}, {"page": "home", "helpful": True},
             {"page": "product", "helpful": True}, {"page": "product", "helpful": False}]
    check("the CPT trace: home fine, product needs work, about no votes yet", summarize_feedback(votes, ["home", "product", "about"], 50) == [
        {"page": "home", "yes": 2, "total": 2, "status": "fine"},
        {"page": "product", "yes": 1, "total": 3, "status": "needs work"},
        {"page": "about", "yes": 0, "total": 0, "status": "no votes yet"}])

    # Only an Admin reads the votes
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
    user, admin = client_for("zz_user"), client_for("zz_admin")
    check("the test accounts can sign in", None not in (user, admin))
    check("a visitor without an account cannot read the votes", anon.get(FEEDBACK).status_code == 401)
    check("an account that is not an Admin cannot read the votes", user.get(FEEDBACK).status_code == 403)
    r = admin.get(FEEDBACK)
    body = r.get_json() or {}
    lines = {line["page"]: line for line in body.get("pages", [])}
    check("an Admin gets a line for every page", r.status_code == 200 and "home" in lines and "product" in lines and "news" in lines, list(lines))
    check("the lines count the saved votes", lines.get("product", {}).get("total") == 1 and lines["product"]["status"] == "needs work"
          and lines.get("news", {}).get("status") == "no votes yet" and body.get("total") == count(), lines.get("product"))
    check("the notes come with the summary", [n["note"] for n in body.get("notes", [])] == ["The timeline was hard to read."], body.get("notes"))
    r = admin.get(FEEDBACK, query_string={"page": "product"})
    check("an Admin reads one page's notes", r.status_code == 200 and [n["note"] for n in (r.get_json() or {}).get("notes", [])]
          == ["The timeline was hard to read."], r.get_json())
    check("a page the site does not have is a 404", admin.get(FEEDBACK, query_string={"page": "nowhere"}).status_code == 404)

    with app.app_context():
        db.session.remove()
    if real_before is not None:
        check("the real dev database was not touched", sha256(REAL_DB) == real_before)
    print(f"\n{'ALL PASSED' if not _failures else f'{len(_failures)} FAILED'}")
    return 0 if not _failures else 1


if __name__ == "__main__":
    sys.exit(main())
