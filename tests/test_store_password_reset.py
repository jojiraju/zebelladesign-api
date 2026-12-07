import re

from rest_framework.test import APIClient

from tests.conftest_store import PASSWORD, customer_client


def reset(identifier):
    return APIClient().post("/api/store/auth/password-reset", {"identifier": identifier}, format="json")


def confirm(token, password="new-garden-path-77"):
    return APIClient().post("/api/store/auth/password-reset/confirm", {"token": token, "password": password}, format="json")


def token_from(mail) -> str:
    return re.search(r"/reset-password\?token=([^\s]+)", mail.body).group(1)


def test_reset_sends_link_for_customer(mailoutbox, settings):
    customer_client()
    r = reset("priya")
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert len(mailoutbox) == 1
    assert mailoutbox[0].to == ["priya@example.com"]
    assert f"{settings.SITE_URL}/reset-password?token=" in mailoutbox[0].body


def test_reset_by_email_works_too(mailoutbox):
    customer_client()
    reset("PRIYA@example.com")
    assert len(mailoutbox) == 1


def test_reset_unknown_or_staff_identifier_still_ok_and_sends_nothing(mailoutbox, make_user):
    make_user(role="admin", email="boss@x.com")
    for ident in ["nobody", "boss@x.com", ""]:
        r = reset(ident)
        assert r.status_code == 200 and r.json() == {"ok": True}
    assert mailoutbox == []


def test_confirm_sets_password_and_ends_sessions(mailoutbox):
    client, _ = customer_client()
    reset("priya")
    r = confirm(token_from(mailoutbox[0]))
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert client.get("/api/store/auth/me").status_code == 401
    login = lambda pw: APIClient().post("/api/store/auth/login", {"username": "priya", "password": pw}, format="json")
    assert login("new-garden-path-77").status_code == 200
    assert login(PASSWORD).status_code == 401


def test_confirm_rejects_reused_or_garbage_token(mailoutbox):
    customer_client()
    reset("priya")
    token = token_from(mailoutbox[0])
    assert confirm(token).status_code == 200
    r = confirm(token, "another-garden-88")
    assert r.status_code == 400 and r.json()["error"] == "This reset link is invalid or has expired."
    for junk in ["abc", "x.y"]:  # The scope allows 5 attempts an hour; this test already used 3.
        assert confirm(junk).status_code == 400


def test_confirm_runs_password_validators(mailoutbox):
    customer_client()
    reset("priya")
    r = confirm(token_from(mailoutbox[0]), "12345678")
    assert r.status_code == 400 and "password" in r.json()["fields"]


def test_reset_email_has_branded_html_with_link(mailoutbox, settings):
    customer_client()
    reset("priya")
    html = next(c for c, kind in mailoutbox[0].alternatives if kind == "text/html")
    assert "Reset your password" in html and "/brand/logo-mark.png" in html
    assert f'href="{settings.SITE_URL}/reset-password?token={token_from(mailoutbox[0])}"' in html
