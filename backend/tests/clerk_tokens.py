"""Clerk dev helper: prints a session JWT (or --ticket sign-in ticket) for a test user, creating it if needed."""
import json
import os
import sys
import urllib.parse
import urllib.request

from dotenv import load_dotenv

load_dotenv("/app/backend/.env")
SK = os.environ["CLERK_SECRET_KEY"]


def bapi(path, body=None, method="POST"):
    req = urllib.request.Request("https://api.clerk.com/v1" + path, data=json.dumps(body).encode() if body else None,
                                 method=method, headers={"Authorization": "Bearer " + SK, "Content-Type": "application/json",
                                                         "User-Agent": "emergent-test"})
    return json.load(urllib.request.urlopen(req))


def user_id(email):
    found = bapi(f"/users?email_address={urllib.parse.quote(email)}", method="GET")
    if found:
        return found[0]["id"]
    return bapi("/users", {"email_address": [email], "password": "Test-pass-12345!", "skip_password_checks": True})["id"]


if __name__ == "__main__":
    uid = user_id(sys.argv[1])
    if "--ticket" in sys.argv:
        print(bapi("/sign_in_tokens", {"user_id": uid, "expires_in_seconds": 600})["token"])
    else:
        s = bapi("/sessions", {"user_id": uid})
        print(bapi(f"/sessions/{s['id']}/tokens", {"expires_in_seconds": 600})["jwt"])
