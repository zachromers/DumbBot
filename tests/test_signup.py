import re

import pytest

from conftest import ME
from dumbbot.signup import CONSENT_TEXT, normalize_us_number
from test_app import form, post_signed

GOOD = {"phone": "(212) 555-0123", "sms_consent": "yes", "terms": "yes"}


def test_home_redirects_to_signup(make_client):
    resp = make_client().get("/")
    assert resp.status_code == 302 and resp.location == "/signup"


def test_form_has_required_disclosures(make_client):
    html = make_client(support_email="help@example.com").get("/signup").get_data(as_text=True)
    for text in (
        'type="tel"', "Msg &amp; data rates may apply", "Message frequency varies",
        "HELP for help", "STOP to opt out", 'href="/terms"', 'href="/privacy"',
        "Yes, sign me up!", "help@example.com",
    ):
        assert text in html
    boxes = re.findall(r'<input type="checkbox"[^>]*>', html)
    assert len(boxes) == 2
    assert not any("checked" in box for box in boxes)


def test_signup_records_consent_once(make_client, store, sender):
    client = make_client()
    for _ in range(2):
        resp = client.post("/signup", data=GOOD)
        assert resp.status_code == 303 and resp.location == "/signup/done"
    assert [number for number, _ in store.signups()] == ["+12125550123"]
    assert sender.sent == []  # an unverified number must never trigger a text


@pytest.mark.parametrize("field", ["phone", "sms_consent", "terms"])
def test_each_field_is_required(make_client, store, field):
    data = {k: v for k, v in GOOD.items() if k != field}
    resp = make_client().post("/signup", data=data)
    assert resp.status_code == 400
    assert f'id="{field}-error"' in resp.get_data(as_text=True)
    assert store.signups() == []


def test_submitted_phone_is_escaped(make_client):
    resp = make_client().post("/signup", data={**GOOD, "phone": '"><script>x</script>'})
    assert resp.status_code == 400
    assert "<script>" not in resp.get_data(as_text=True)


def test_oversized_form_is_rejected(make_client):
    assert make_client().post("/signup", data={**GOOD, "x": "a" * 10_000}).status_code == 413


def test_signup_does_not_grant_access(make_client, responder, sender):
    client = make_client()
    client.post("/signup", data=GOOD)
    post_signed(client, form("hi", sender="+12125550123"))
    assert responder.calls == [] and sender.sent == []


@pytest.mark.parametrize("path", ["/signup/done", "/terms", "/privacy"])
def test_static_pages(make_client, path):
    assert make_client().get(path).status_code == 200


def test_privacy_policy_meets_a2p_requirements(make_client):
    html = make_client(brand_name="Acme & Co").get("/privacy").get_data(as_text=True)
    assert "<h1>Privacy Policy</h1>" in html
    assert "What we collect" in html and "How we use it" in html
    assert (
        "We do not sell or share your SMS opt-in data or personal information "
        "with third parties for marketing purposes"
    ) in html
    assert 'Acme &amp; Co ("we")' in html


def test_terms_meet_a2p_requirements(make_client):
    html = make_client(brand_name="Acme & Co").get("/terms").get_data(as_text=True)
    assert "<h1>Terms of Service</h1>" in html
    assert "<h2>SMS Terms</h2>" in html
    assert "message and data rates may apply" in html.lower()
    assert "operated by Acme &amp; Co" in html


def test_privacy_uses_configured_retention(make_client):
    assert "after 6 hours" in make_client(history_ttl_hours=6.0).get("/privacy").get_data(as_text=True)


def test_signups_command(make_client, store):
    store.record_signup("+12125550123", CONSENT_TEXT)
    store.record_signup(ME, CONSENT_TEXT)
    out = make_client().application.test_cli_runner().invoke(args=["signups"]).output.splitlines()
    assert out[0].startswith("+12125550123") and out[0].endswith("pending")
    assert out[1].startswith(ME) and out[1].endswith("allowed")


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("2125550123", "+12125550123"),
        ("+1 212.555.0123", "+12125550123"),
        ("1-212-555-0123", "+12125550123"),
        ("555-0123", None),
        ("0125550123", None),
        ("+44 20 7946 0958", None),
        ("call 2125550123", None),
        ("", None),
    ],
)
def test_normalize_us_number(raw, expected):
    assert normalize_us_number(raw) == expected
