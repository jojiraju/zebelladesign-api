import pytest

from tests.conftest_store import register


@pytest.fixture
def sign_up(django_capture_on_commit_callbacks):
    def run(**kw):
        with django_capture_on_commit_callbacks(execute=True):
            return register(**kw)

    return run


def _html(mail):
    return next(content for content, kind in mail.alternatives if kind == "text/html")


def test_new_customer_gets_designed_welcome_email(sign_up, mailoutbox, settings):
    r = sign_up(username="Priya_s", email="P@X.com")
    assert r.status_code == 201
    assert len(mailoutbox) == 1
    mail = mailoutbox[0]
    assert mail.to == ["p@x.com"]
    assert "welcome" in mail.subject.lower()
    html = _html(mail)
    assert "Welcome to Zebella Designs" in html and "Priya" in html
    assert settings.SITE_URL in html and "/brand/logo-mark.png" in html and "/brand/logo-wordmark.png" in html
    assert settings.SITE_URL in mail.body


def test_failed_sign_up_sends_nothing(sign_up, mailoutbox):
    sign_up(username="Priya", email="a@x.com")
    mailoutbox.clear()
    assert sign_up(username="Priya", email="b@x.com").status_code == 400
    assert mailoutbox == []


def test_mail_failure_does_not_block_sign_up(sign_up, settings):
    settings.EMAIL_BACKEND = "tests.test_order_emails.BrokenBackend"
    assert sign_up(username="Asha", email="asha@x.com").status_code == 201
