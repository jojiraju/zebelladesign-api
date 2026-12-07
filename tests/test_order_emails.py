import pytest

from tests.conftest_orders import make_order

URL = "/api/admin/orders"


@pytest.fixture
def staff(api_as, make_user):
    return api_as(user=make_user(role="fulfillment", email="d@x.com"))


@pytest.fixture
def act(staff, django_capture_on_commit_callbacks):
    def run(order, body):
        with django_capture_on_commit_callbacks(execute=True):
            r = staff.patch(f"{URL}/{order.pk}", body)
        assert r.status_code == 200, r.data
        return r

    return run


def status(value):
    return {"action": "status", "status": value}


def tracking(carrier="DTDC", number="T123", url="https://track.example/T123"):
    return {"action": "tracking", "carrier": carrier, "trackingNumber": number, "url": url}


def test_marking_shipped_emails_customer(act, mailoutbox):
    order = make_order(status="packed")
    act(order, status("shipped"))
    assert len(mailoutbox) == 1
    mail = mailoutbox[0]
    assert mail.to == ["c@example.com"]
    assert order.pk in mail.subject and "shipped" in mail.subject.lower()


def test_tracking_that_ships_order_emails_tracking_details(act, mailoutbox):
    order = make_order(status="packed")
    act(order, tracking())
    assert len(mailoutbox) == 1
    body = mailoutbox[0].body
    assert "DTDC" in body and "T123" in body and "https://track.example/T123" in body


def test_tracking_added_after_shipping_emails_details_once(act, mailoutbox):
    order = make_order(status="packed")
    act(order, status("shipped"))
    act(order, tracking())
    assert len(mailoutbox) == 2 and "T123" in mailoutbox[1].body
    act(order, tracking(number="T999"))
    assert len(mailoutbox) == 2


def test_tracking_before_shipping_sends_nothing(act, mailoutbox):
    act(make_order(status="processing"), tracking())
    assert mailoutbox == []


def test_delivered_emails_customer(act, mailoutbox):
    order = make_order(status="shipped")
    act(order, status("delivered"))
    assert len(mailoutbox) == 1 and "delivered" in mailoutbox[0].subject.lower()


def test_cancelling_paid_order_emails_refund_note(act, mailoutbox):
    order = make_order(status="processing", payment="paid")
    act(order, status("cancelled"))
    assert len(mailoutbox) == 1
    assert "cancelled" in mailoutbox[0].subject.lower() and "refund" in mailoutbox[0].body.lower()


def test_cancelling_unpaid_order_sends_nothing(act, mailoutbox):
    act(make_order(status="awaiting_payment", payment="pending", reserved=2), status("cancelled"))
    assert mailoutbox == []


def test_packed_sends_nothing(act, mailoutbox):
    act(make_order(status="processing"), status("packed"))
    assert mailoutbox == []


def test_mail_failure_does_not_block_status_change(act, mailoutbox, settings):
    settings.EMAIL_BACKEND = "tests.test_order_emails.BrokenBackend"
    order = make_order(status="packed")
    act(order, status("shipped"))
    order.refresh_from_db()
    assert order.fulfillment_status == "shipped"


class BrokenBackend:
    def __init__(self, *args, **kwargs):
        pass

    def send_messages(self, messages):
        raise OSError("mail server down")


def _html(mail):
    alternatives = [content for content, kind in mail.alternatives if kind == "text/html"]
    assert len(alternatives) == 1, "email should carry a designed HTML version"
    return alternatives[0]


def test_status_emails_have_designed_html_with_product_photo(act, mailoutbox, settings):
    order = make_order(status="packed")
    order.items.update(image="products/gown.webp")
    act(order, tracking())
    html = _html(mailoutbox[0])
    assert f"{settings.MEDIA_URL}products/gown.webp" in html
    assert "Your order is on its way" in html and "T123" in html and order.items.first().name in html
    assert "/brand/logo-mark.png" in html and "/brand/logo-wordmark.png" in html


@pytest.mark.parametrize(("start", "move", "heading"), [
    ("shipped", "delivered", "Your order has been delivered"),
    ("processing", "cancelled", "Your order has been cancelled"),
])
def test_other_status_emails_have_html(act, mailoutbox, start, move, heading):
    act(make_order(status=start), status(move))
    assert heading in _html(mailoutbox[0])


def test_html_escapes_customer_text(act, mailoutbox):
    order = make_order(status="packed")
    order.items.update(name="<script>x</script>")
    act(order, status("shipped"))
    html = _html(mailoutbox[0])
    assert "<script>x" not in html and "&lt;script&gt;" in html
