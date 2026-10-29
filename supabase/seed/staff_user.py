"""Give an admin-panel user the admin or viewer role (PRD S11).

Usage: uv run python supabase/seed/staff_user.py EMAIL admin|viewer|none [--create]

The role lives in the user's app_metadata, which only the service role can write (a user can
edit their own user_metadata, so a role there would mean nothing). With --create a missing user
is made with a confirmed email and a password typed at the prompt; the password is never stored
or printed. "none" takes the role away. Reads SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.
"""

from __future__ import annotations

import getpass
import os
import sys

import httpx
from dotenv import load_dotenv

ROLES = ("admin", "viewer", "none")


class StaffUserError(Exception):
    pass


def _find(client: httpx.Client, email: str) -> dict | None:
    page = 1
    while True:
        r = client.get("/auth/v1/admin/users", params={"page": page, "per_page": 200})
        r.raise_for_status()
        users = r.json().get("users", [])
        for user in users:
            if (user.get("email") or "").lower() == email.lower():
                return user
        if len(users) < 200:
            return None
        page += 1


def set_staff_role(client: httpx.Client, email: str, role: str, password: str | None = None) -> str:
    """Returns "created", "updated" or "unchanged". `client` points at the Supabase project with
    the service role key; `password` is only used when the user does not exist yet."""
    if role not in ROLES:
        raise StaffUserError(f"role must be one of {', '.join(ROLES)}")
    wanted = None if role == "none" else role
    user = _find(client, email)
    if user is None:
        if password is None:
            raise StaffUserError("no such user; add --create to make one")
        r = client.post(
            "/auth/v1/admin/users",
            json={
                "email": email,
                "password": password,
                "email_confirm": True,
                "app_metadata": {"role": wanted},
            },
        )
        r.raise_for_status()
        return "created"
    app_metadata = user.get("app_metadata") or {}
    if app_metadata.get("role") == wanted:
        return "unchanged"
    r = client.put(
        f"/auth/v1/admin/users/{user['id']}",
        json={"app_metadata": {**app_metadata, "role": wanted}},
    )
    r.raise_for_status()
    return "updated"


def main(argv: list[str]) -> int:
    args = [a for a in argv if not a.startswith("--")]
    if len(args) != 2 or args[1] not in ROLES:
        print(__doc__.splitlines()[2], file=sys.stderr)
        return 2
    email, role = args
    load_dotenv()
    url, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not url or not key:
        print("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set", file=sys.stderr)
        return 1
    headers = {"apikey": key, "Authorization": f"Bearer {key}"}
    with httpx.Client(base_url=url.rstrip("/"), headers=headers, timeout=15) as client:
        password = None
        if "--create" in argv and _find(client, email) is None:
            password = getpass.getpass(f"Password for {email}: ")
            if len(password) < 8:
                print("use at least 8 characters", file=sys.stderr)
                return 1
        try:
            result = set_staff_role(client, email, role, password)
        except StaffUserError as exc:
            print(exc, file=sys.stderr)
            return 1
        except httpx.HTTPStatusError as exc:
            # The body can echo the request; print only the status.
            print(f"Supabase refused: HTTP {exc.response.status_code}", file=sys.stderr)
            return 1
    print(f"{email}: {result} ({role})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
