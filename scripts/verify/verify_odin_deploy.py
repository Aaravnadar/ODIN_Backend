#!/usr/bin/env python3
"""Verify the files that put the ODIN backend on the class server.

Reads docker-compose.yml, nginx_odin_api.conf and socket/socket_server.py and checks that their ports and names
agree, then asks the app whether the two addresses of the ODIN website get its CORS header. Starts no
container and no Nginx, and touches no database: no route is registered, so only the headers are answered.

Usage:  python scripts/verify/verify_odin_deploy.py        (from the flask repo root)
Exit:   0 all checks passed, 1 otherwise.
"""
import os, re, sys

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
os.chdir(REPO)
sys.path.insert(0, REPO)
os.environ.setdefault("SECRET_KEY", "verify-odin-deploy")

FLASK_PORT, SOCKET_PORT = 8580, 8581  # from the class sign up sheet
HOST = "odin-api.opencodingsociety.com"
SITES = ["https://odin.opencodingsociety.com", "https://open-coding-society.github.io"]
SHARED_IMAGES = {"flask_open", "socket_open", "flask_runner"}  # the template's names, used by other teams
_failures = []


def check(label, cond, detail=""):
    print(("PASS  " if cond else "FAIL  ") + label + (f"   [{detail}]" if detail and not cond else ""))
    if not cond:
        _failures.append(label)


def read(path):
    with open(os.path.join(REPO, path), encoding="utf-8") as fh:
        return fh.read()


def without_comments(text):
    """The text with whole-line and end-of-line # comments taken out."""
    return "\n".join(re.sub(r"(^|\s)#.*$", "", line) for line in text.splitlines())


def services(compose):
    """Each service of a compose file with its own lines: {"web": "image: ...\\n...", ...}."""
    found, name = {}, None
    for line in compose.splitlines():
        head = re.match(r"^  ([a-z_]+):\s*$", line)
        if head:
            name = head.group(1)
            found[name] = ""
        elif name and line.startswith("    "):
            found[name] += line + "\n"
        elif line.strip() and not line.startswith(" "):
            name = None  # a new top-level key ends the service
    return found


def ports(service):
    """The (outside, inside) pairs under a service's ports."""
    return [(int(a), int(b)) for a, b in re.findall(r'-\s*"?(\d+):(\d+)"?', service)]


def locations(nginx):
    """Each location of an Nginx file with the port it proxies to: {"/": 8580, ...}."""
    found = {}
    for path, body in re.findall(r"location\s+(\S+)\s*\{([^}]*)\}", nginx):
        port = re.search(r"proxy_pass\s+http://(?:localhost|127\.0\.0\.1):(\d+)\s*;", body)
        found[path] = int(port.group(1)) if port else None
    return found


def main():
    compose = services(without_comments(read("docker-compose.yml")))
    check("docker-compose.yml has the web, socketio and code_runner services",
          set(compose) == {"web", "socketio", "code_runner"}, str(sorted(compose)))
    web, socket = compose.get("web", ""), compose.get("socketio", "")

    check(f"web is published on {FLASK_PORT}, the same port inside and outside",
          ports(web) == [(FLASK_PORT, FLASK_PORT)], str(ports(web)))
    bind = re.search(r"GUNICORN_CMD_ARGS:.*--bind=0\.0\.0\.0:(\d+)", web)
    check(f"gunicorn listens on {FLASK_PORT} inside the web container",
          bool(bind) and int(bind.group(1)) == FLASK_PORT, bind.group(0) if bind else "no --bind found")

    listens = re.search(r"socketio\.run\([^)]*port\s*=\s*(\d+)", read("socket/socket_server.py"))
    inside = int(listens.group(1)) if listens else None
    check(f"the socket is published on {SOCKET_PORT}, onto the port socket_server.py listens on",
          ports(socket) == [(SOCKET_PORT, inside)], f"{ports(socket)}, listens on {inside}")

    images = {name: (re.search(r"image:\s*(\S+)", body) or [None, None])[1] for name, body in compose.items()}
    check("every image has a name of ODIN's own",
          all(i and i.startswith("odin_") for i in images.values()) and not SHARED_IMAGES & set(images.values()),
          str(images))
    check("the three image names differ", len(set(images.values())) == len(images), str(images))

    nginx = without_comments(read("nginx_odin_api.conf"))
    names = re.findall(r"server_name\s+([^;]+);", nginx)
    check(f"nginx_odin_api.conf answers for {HOST} and nothing else", names == [HOST], str(names))
    proxied = locations(nginx)
    check(f"Nginx sends / to Flask on {FLASK_PORT}", proxied.get("/") == FLASK_PORT, str(proxied))
    check(f"Nginx sends /socket.io/ to the socket on {SOCKET_PORT}",
          proxied.get("/socket.io/") == SOCKET_PORT, str(proxied))
    check("Nginx has no other location", set(proxied) == {"/", "/socket.io/"}, str(sorted(proxied)))
    check("Nginx adds no CORS header of its own", "access-control" not in nginx.lower())

    from __init__ import app
    client = app.test_client()
    for site in SITES:
        r = client.get("/api/odin/site", headers={"Origin": site})
        got = r.headers.getlist("Access-Control-Allow-Origin")
        check(f"{site} is answered with the CORS header, once", got == [site], str(got))
    r = client.get("/api/odin/site", headers={"Origin": "https://odin.opencodingsociety.com.evil.example"})
    check("a look-alike address gets no CORS header", r.headers.getlist("Access-Control-Allow-Origin") == [],
          str(r.headers.getlist("Access-Control-Allow-Origin")))

    print(f"\n{len(_failures)} failed" if _failures else "\nall checks passed")
    return 1 if _failures else 0


if __name__ == "__main__":
    sys.exit(main())
