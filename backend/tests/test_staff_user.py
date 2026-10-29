"""supabase/seed/staff_user.py: the role goes into app_metadata through the Auth Admin API."""

import json

import httpx
import pytest
from staff_user import StaffUserError, set_staff_role


class FakeAuth:
    """Just enough of Supabase's /auth/v1/admin/users to see what the script sends."""

    def __init__(self, users=None):
        self.users = {u["id"]: u for u in users or []}
        self.calls: list[tuple[str, str, dict | None]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.calls.append((request.method, request.url.path, body))
        if request.method == "GET":
            return httpx.Response(200, json={"users": list(self.users.values())})
        if request.method == "POST":
            uid = f"u{len(self.users) + 1}"
            self.users[uid] = {"id": uid, **body}
            return httpx.Response(200, json=self.users[uid])
        uid = request.url.path.rsplit("/", 1)[-1]
        self.users[uid].update(body)
        return httpx.Response(200, json=self.users[uid])

    def client(self) -> httpx.Client:
        return httpx.Client(base_url="https://p.supabase.co", transport=httpx.MockTransport(self))


def test_creates_a_confirmed_user_with_the_role():
    auth = FakeAuth()
    assert set_staff_role(auth.client(), "boss@shop.test", "admin", "long-password") == "created"
    method, path, body = auth.calls[-1]
    assert (method, path) == ("POST", "/auth/v1/admin/users")
    assert body["app_metadata"] == {"role": "admin"} and body["email_confirm"] is True


def test_changes_only_the_role_of_an_existing_user():
    existing = {"id": "u1", "email": "Staff@Shop.test", "app_metadata": {"provider": "email"}}
    auth = FakeAuth([existing])
    assert set_staff_role(auth.client(), "staff@shop.test", "viewer") == "updated"
    method, path, body = auth.calls[-1]
    assert (method, path) == ("PUT", "/auth/v1/admin/users/u1")
    assert body == {"app_metadata": {"provider": "email", "role": "viewer"}}
    assert set_staff_role(auth.client(), "staff@shop.test", "viewer") == "unchanged"
    assert set_staff_role(auth.client(), "staff@shop.test", "none") == "updated"
    assert auth.users["u1"]["app_metadata"]["role"] is None


def test_refuses_unknown_roles_and_missing_users_without_a_password():
    auth = FakeAuth()
    with pytest.raises(StaffUserError):
        set_staff_role(auth.client(), "x@shop.test", "owner")
    with pytest.raises(StaffUserError):
        set_staff_role(auth.client(), "x@shop.test", "admin")
    assert all(method == "GET" for method, _, _ in auth.calls)  # nothing was written
