from rest_framework.test import APIClient

PASSWORD = "rose-garden-2026"


def register(client=None, **over):
    client = client or APIClient()
    body = {"name": "Priya S", "username": "priya", "email": "priya@example.com", "password": PASSWORD}
    body.update(over)
    return client.post("/api/store/auth/register", body, format="json")


def customer_client(**over):
    """A client signed in as a fresh customer. Returns (client, session body)."""
    r = register(**over)
    assert r.status_code == 201, r.json()
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {r.json()['token']}")
    return client, r.json()


def address(**over):
    a = {
        "fullName": "Priya S",
        "phone": "9876543210",
        "line1": "12 MG Road",
        "city": "Kochi",
        "state": "Kerala",
        "pincode": "682001",
        "country": "India",
    }
    a.update(over)
    return a
