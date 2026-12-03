#!/usr/bin/env python3
"""Verify the files that put the ODIN backend on the class server.

Reads docker-compose.yml, nginx_odin_api.conf and socket/socket_server.py and checks each against the ports
and the name the class sign up sheet gives ODIN, then asks the app whether the two addresses of the ODIN
website get its CORS header. Starts no container and no Nginx, and touches no database: no route is
registered, so only the headers are answered.

The two files are read as text, with the layout they have today. A check that cannot read a file the way it
expects fails, so a new layout shows up here and is not passed over.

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
LOCAL = "127.0.0.1"  # Nginx on the same server is the only caller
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
    found, name, inside = {}, None, False
    for line in compose.splitlines():
        if re.match(r"^\S", line):
            inside = line.rstrip() == "services:"  # any other top-level key ends the services
            name = None
            continue
        head = re.match(r"^  (\S[^:]*):\s*$", line)
        if inside and head:
            name = head.group(1)
            found[name] = ""
        elif inside and name and line.startswith("    "):
            found[name] += line + "\n"
    return found


def ports(service):
    """The (address, outside, inside) of each line under a service's ports; the address is "" when none is given."""
    lines = re.search(r"^    ports:\n((?:      .*\n)+)", service, re.M)
    if not lines:
        return []
    found = []
    for line in lines.group(1).splitlines():
        entry = re.match(r'^\s*-\s*"?(?:([\d.]+):)?(\d+):(\d+)"?\s*$', line)
        found.append((entry.group(1) or "", int(entry.group(2)), int(entry.group(3))) if entry else line.strip())
    return found


def locations(nginx):
    """Each location of an Nginx file, by everything between the word and its brace, with its own lines."""
    return {head.strip(): body for head, body in re.findall(r"\blocation\b([^{;]*)\{([^}]*)\}", nginx)}


def proxied(body):
    """The port a location proxies to on this server, or what it says in its place."""
    target = re.findall(r"proxy_pass\s+([^;]+);", body or "")
    port = re.fullmatch(r"http://(?:localhost|127\.0\.0\.1):(\d+)", target[0]) if len(target) == 1 else None
    return int(port.group(1)) if port else target


def main():
    compose = services(without_comments(read("docker-compose.yml")))
    check("docker-compose.yml has the web, socketio and code_runner services",
          set(compose) == {"web", "socketio", "code_runner"}, str(sorted(compose)))
    web, socket = compose.get("web", ""), compose.get("socketio", "")

    check(f"web is published on {FLASK_PORT} of {LOCAL} only, the same port inside and outside",
          ports(web) == [(LOCAL, FLASK_PORT, FLASK_PORT)], str(ports(web)))
    binds = re.findall(r"--bind=(\S+?)[\s\"']", web)
    check(f"gunicorn listens on {FLASK_PORT} inside the web container", binds == [f"0.0.0.0:{FLASK_PORT}"], str(binds))
    check("nothing in the web service replaces the Dockerfile's command",
          not re.search(r"^    (command|entrypoint):", web, re.M))
    check("the web service runs as a production server, whatever .env says",
          bool(re.search(r'^      IS_PRODUCTION:\s*"true"\s*$', web, re.M)))
    # The cookies are set for every opencodingsociety.com host, so the template's default names would be
    # shared with the other backends there
    cookies = dict(re.findall(r'^      (JWT_TOKEN_NAME|SESSION_COOKIE_NAME):\s*"([^"]+)"\s*$', web, re.M))
    template = {"JWT_TOKEN_NAME": "jwt_python_flask", "SESSION_COOKIE_NAME": "sess_python_flask"}
    check("the sign-in cookies have names of ODIN's own, not the template's",
          set(cookies) == set(template) and all(cookies[k] != template[k] and "odin" in cookies[k] for k in template)
          and len(set(cookies.values())) == 2, str(cookies))

    listens = re.findall(r"socketio\.run\([^)]*port\s*=\s*(\d+)", read("socket/socket_server.py"))
    inside = int(listens[0]) if len(listens) == 1 else None
    check(f"the socket is published on {SOCKET_PORT} of {LOCAL} only, onto the port socket_server.py listens on",
          inside is not None and ports(socket) == [(LOCAL, SOCKET_PORT, inside)], f"{ports(socket)}, listens on {listens}")
    check("code_runner publishes no port", ports(compose.get("code_runner", "")) == [])

    images = {name: re.findall(r"^    image:\s*(\S+)\s*$", body, re.M) for name, body in compose.items()}
    named = [found[0] for found in images.values() if len(found) == 1]
    check("every service has one image, with a name of ODIN's own",
          len(named) == len(images) and all(n.startswith("odin_") for n in named) and not SHARED_IMAGES & set(named),
          str(images))
    check("the image names differ", len(set(named)) == len(named), str(images))

    nginx = without_comments(read("nginx_odin_api.conf"))
    check("nginx_odin_api.conf has one server", len(re.findall(r"\bserver\s*\{", nginx)) == 1)
    names = re.findall(r"server_name\s+([^;]+);", nginx)
    check(f"it answers for {HOST} and nothing else", names == [HOST], str(names))
    found = locations(nginx)
    check("it has the locations / and /socket.io/ and no other, of any kind",
          sorted(found) == ["/", "/socket.io/"] and len(re.findall(r"\blocation\b", nginx)) == 2, str(sorted(found)))
    check(f"/ goes to Flask on {FLASK_PORT}", proxied(found.get("/")) == FLASK_PORT, str(proxied(found.get("/"))))
    sock = found.get("/socket.io/", "")
    check(f"/socket.io/ goes to the socket on {SOCKET_PORT}", proxied(sock) == SOCKET_PORT, str(proxied(sock)))
    check("/socket.io/ passes on the headers that keep a connection open",
          bool(re.search(r"proxy_http_version\s+1\.1;", sock) and re.search(r"proxy_set_header\s+Upgrade\s+\$http_upgrade;", sock)
               and re.search(r'proxy_set_header\s+Connection\s+"upgrade";', sock)))
    check("Nginx adds no CORS header of its own", "access-control" not in nginx.lower())

    from __init__ import app
    client = app.test_client()
    for site in SITES:
        r = client.get("/api/odin/site", headers={"Origin": site})
        got = r.headers.getlist("Access-Control-Allow-Origin")
        check(f"{site} is answered with the CORS header, once", got == [site], str(got))
    # The contact form and the admin page send JSON with the visitor's login, so the browser asks
    # first (a preflight) whether the site may send it, and then whether it may read the answer.
    # The same goes for the frontend on a laptop, at http://localhost:4500.
    for site in SITES + ["http://localhost:4500"]:
        for method, path in (("POST", "/api/odin/contact"), ("PUT", "/api/odin/site"), ("PUT", "/api/odin/section"),
                             ("PUT", "/api/odin/messages")):
            r = client.options(path, headers={"Origin": site, "Access-Control-Request-Method": method,
                                              "Access-Control-Request-Headers": "content-type, x-origin"})
            allowed = {m.strip() for m in r.headers.get("Access-Control-Allow-Methods", "").split(",")}
            headers = r.headers.get("Access-Control-Allow-Headers", "").lower()
            check(f"{site} may send {method} {path} with its login",
                  r.headers.getlist("Access-Control-Allow-Origin") == [site] and method in allowed
                  and r.headers.get("Access-Control-Allow-Credentials") == "true"
                  and "content-type" in headers and "x-origin" in headers,
                  f"{r.status_code} {dict(r.headers)}")
    # This script loads the app without its routes, so the answer itself is a 404 here; the CORS
    # headers are the app's, on every answer, which is what the browser needs to read it
    r = client.post("/api/odin/contact", json={}, headers={"Origin": SITES[0]})
    check("the site may read the answer to a request sent with its login",
          r.headers.getlist("Access-Control-Allow-Origin") == [SITES[0]]
          and r.headers.get("Access-Control-Allow-Credentials") == "true", str(dict(r.headers)))
    for stranger in ("https://odin.opencodingsociety.com.evil.example", "http://odin.opencodingsociety.com"):
        r = client.options("/api/odin/contact", headers={"Origin": stranger, "Access-Control-Request-Method": "POST"})
        check(f"{stranger} is not told it may send the contact form", r.headers.getlist("Access-Control-Allow-Origin") == [],
              str(r.headers.getlist("Access-Control-Allow-Origin")))
    for stranger in ("https://odin.opencodingsociety.com.evil.example", "http://odin.opencodingsociety.com"):
        r = client.get("/api/odin/site", headers={"Origin": stranger})
        check(f"{stranger} gets no CORS header", r.headers.getlist("Access-Control-Allow-Origin") == [],
              str(r.headers.getlist("Access-Control-Allow-Origin")))

    print(f"\n{len(_failures)} failed" if _failures else "\nall checks passed")
    return 1 if _failures else 0


if __name__ == "__main__":
    sys.exit(main())
