import hashlib
import hmac

from app.meta import verify_signature

SECRET = "app-secret"
BODY = b'{"object":"whatsapp_business_account"}'


def sign(body, secret=SECRET):
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_valid_signature_is_accepted():
    assert verify_signature(SECRET, BODY, sign(BODY))


def test_tampered_body_is_rejected():
    assert not verify_signature(SECRET, BODY + b" ", sign(BODY))


def test_wrong_secret_is_rejected():
    assert not verify_signature(SECRET, BODY, sign(BODY, secret="other"))


def test_missing_or_malformed_header_is_rejected():
    assert not verify_signature(SECRET, BODY, None)
    assert not verify_signature(SECRET, BODY, "")
    assert not verify_signature(SECRET, BODY, sign(BODY).removeprefix("sha256="))


def test_no_configured_secret_rejects_everything():
    assert not verify_signature("", BODY, sign(BODY, secret=""))
