#!/usr/bin/env python3
"""Verify the ODIN account records end to end: every sign-up is counted, a signed-in account saves
and reads its own eye-tracking demo runs, and only an Admin reads every account.

Runs the real app against a throwaway SQLite database and checksums the real dev DB
before and after to prove it was never touched.

Usage:  python scripts/verify/verify_odin_records.py        (from the flask repo root)
Exit:   0 all checks passed, 1 otherwise.
"""
import hashlib, os, secrets, sys, tempfile
from unittest import mock

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
os.chdir(REPO)
sys.path.insert(0, REPO)
os.environ.setdefault("SECRET_KEY", "verify-odin-records")

REAL_DB = os.path.join(REPO, "instance", "volumes", "user_management.db")
PASSWORD = "Aa1!" + secrets.token_urlsafe(16)
RUNS = "/api/odin/assessments"
ADMIN = "/api/odin/admin"
GOOD_RUN = {"pursuit_on_target": 0.8, "pursuit_error_px": 22.5, "saccade_latency_ms": 450,
            "saccade_hit_rate": 1, "fixation_drift_px": 5, "duration_s": 42}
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
    engine = create_engine(f"sqlite:///{os.path.join(tempfile.mkdtemp(prefix='odin-records-'), 'new.db')}")
    with app.app_context():
        db.engines[None] = engine
    import main as flask_main  # noqa: F401 - registers every model and blueprint
    from model import account_types
    from model.user import User
    from model.odin_record import OdinAssessment, OdinSignup, scores, MAX_RUNS_PER_ACCOUNT
    app.config["TESTING"] = True
    with app.app_context():
        db.create_all()

    def account(uid, role):
        with app.app_context():
            db.session.add(User(name=uid, uid=uid, password=PASSWORD, role=role))
            db.session.commit()
            User.query.filter_by(_uid=uid).first().activate()

    def client_for(uid):
        client = app.test_client()
        ok = client.post("/login", data={"username": uid, "password": PASSWORD}).status_code == 302
        return client if ok else None

    # The score is worked out from the measures, the same way every time
    best = scores({**GOOD_RUN, "pursuit_on_target": 1, "saccade_latency_ms": 200, "fixation_drift_px": 0})
    worst = scores({**GOOD_RUN, "pursuit_on_target": 0, "saccade_hit_rate": 0, "fixation_drift_px": 500})
    check("perfect measures score 100 and are steady", best["score"] == 100 and best["band"] == "steady", best)
    check("the worst measures score 0 and are uneven", worst["score"] == 0 and worst["band"] == "uneven", worst)
    middle = scores(GOOD_RUN)
    check("a middling run scores between them, each task from 0 to 100",
          0 < middle["score"] < 100 and all(0 <= middle[k] <= 100 for k in ("pursuit_score", "saccade_score", "fixation_score")), middle)

    # Signing up is counted
    anon = app.test_client()
    with mock.patch("api.user.GitHubUser.get", return_value=({}, 200)):
        r = anon.post("/api/user", json={"name": "New Person", "uid": "zz_new_person", "password": PASSWORD,
                                         "email": "new@example.com", "accountType": "mentor"})
    with app.app_context():
        rows = OdinSignup.query.filter_by(uid="zz_new_person").all()
        new_user = User.query.filter_by(_uid="zz_new_person").first()
    check("a sign-up makes the account", r.status_code == 200 and new_user is not None, r.get_json())
    check("a sign-up is counted once, with the account's id, name and role",
          len(rows) == 1 and new_user is not None and rows[0].user_id == new_user.id
          and rows[0].name == "New Person" and rows[0].role == new_user.role, [row.read() for row in rows])
    with mock.patch("api.user.GitHubUser.get", return_value=({}, 200)):
        anon.post("/api/user", json={"name": "New Person", "uid": "zz_new_person", "password": PASSWORD,
                                     "email": "new@example.com", "accountType": "mentor"})
    with app.app_context():
        check("signing up again with a taken user ID is not counted again", OdinSignup.query.filter_by(uid="zz_new_person").count() == 1)
    with app.app_context(), mock.patch.object(db.session, "commit", side_effect=RuntimeError("database down")):
        failed = OdinSignup.record(new_user if new_user else User.query.first())
    check("a sign-up that cannot be counted reports it and does not raise", failed is False)

    # Saving and reading runs
    account("zz_user", "User")
    account("zz_other", "User")
    account("zz_admin", account_types.admin_role())
    user, other, admin = client_for("zz_user"), client_for("zz_other"), client_for("zz_admin")
    check("the test accounts can sign in", None not in (user, other, admin))

    check("reading runs needs a sign-in", anon.get(RUNS).status_code == 401)
    check("saving a run needs a sign-in", anon.post(RUNS, json=GOOD_RUN).status_code == 401)
    r = user.post(RUNS, json=GOOD_RUN)
    saved = r.get_json() or {}
    check("a signed-in account saves a run, and gets back its scores", r.status_code == 201
          and saved.get("score") == middle["score"] and saved.get("band") == middle["band"], saved)
    check("a score the page sends is not used", user.post(RUNS, json={**GOOD_RUN, "score": 100}).status_code == 400)
    for label, bad in (("a missing measure", {k: v for k, v in GOOD_RUN.items() if k != "duration_s"}),
                       ("a measure that is text", {**GOOD_RUN, "pursuit_on_target": "0.8"}),
                       ("a measure that is true", {**GOOD_RUN, "saccade_hit_rate": True}),
                       ("a share above 1", {**GOOD_RUN, "pursuit_on_target": 1.5}),
                       ("a negative time", {**GOOD_RUN, "saccade_latency_ms": -1})):
        r = user.post(RUNS, json=bad)
        check(f"a run with {label} is refused with a message", r.status_code == 400 and bool((r.get_json() or {}).get("message")), r.get_json())
    check("a body that is not a JSON object is refused", user.post(RUNS, json=[GOOD_RUN]).status_code == 400)
    with app.app_context():
        check("refused runs saved nothing", OdinAssessment.query.count() == 1)

    other.post(RUNS, json={**GOOD_RUN, "pursuit_on_target": 0.2})
    mine = user.get(RUNS).get_json() or {}
    check("an account reads only its own runs", mine.get("uid") == "zz_user" and len(mine.get("runs", [])) == 1, mine)

    # The admin page
    check("an account that is not an Admin cannot read every account", user.get(ADMIN).status_code == 403)
    check("a visitor without an account cannot read every account", anon.get(ADMIN).status_code == 401)
    r = admin.get(ADMIN)
    body = r.get_json() or {}
    accounts = {a["uid"]: a for a in body.get("accounts", [])}
    check("an Admin reads every account with its runs", r.status_code == 200
          and accounts.get("zz_user", {}).get("run_count") == 1 and accounts.get("zz_other", {}).get("run_count") == 1
          and body.get("run_count") == 2 and body.get("account_count") == len(accounts), body.get("run_count"))
    check("the admin page sends no password", all("password" not in a for a in accounts.values()))
    check("the admin page counts sign-ups, with one count for each of the last 14 days",
          body.get("signups", {}).get("total") == 1 and body["signups"]["last_7_days"] == 1
          and len(body["signups"]["by_day"]) == 14 and sum(day["count"] for day in body["signups"]["by_day"]) == 1, body.get("signups"))
    check("an account made through sign-up shows when it signed up",
          bool(accounts.get("zz_new_person", {}).get("signed_up_at")) and accounts.get("zz_user", {}).get("signed_up_at") is None)

    # One account keeps a limited number of runs
    with app.app_context():
        user_id = User.query.filter_by(_uid="zz_user").first().id
        for _ in range(MAX_RUNS_PER_ACCOUNT + 2):
            OdinAssessment.save(user_id, {**GOOD_RUN})
        check(f"an account keeps its newest {MAX_RUNS_PER_ACCOUNT} runs", OdinAssessment.query.filter_by(user_id=user_id).count() == MAX_RUNS_PER_ACCOUNT)

    # A guest, whose account type lists the requests it may make, can use the demo
    with app.app_context():
        guest_role = account_types.guest_roles()[0]
    account("zz_guest", guest_role)
    guest = client_for("zz_guest")
    check("a guest can save and read its demo runs",
          guest is not None and guest.post(RUNS, json=GOOD_RUN).status_code == 201 and guest.get(RUNS).status_code == 200)

    real_after = sha256(REAL_DB) if os.path.exists(REAL_DB) else None
    check("the real dev database was not touched", real_before == real_after)

    print(f"\n{'ALL PASSED' if not _failures else f'{len(_failures)} FAILED'}")
    return 0 if not _failures else 1


if __name__ == "__main__":
    sys.exit(main())
