"""Regression tests for #62: Fastly Client Challenge HTML (HTTP 200)
must not crash with JSONDecodeError when fetching the auth token."""
import json

from howlongtobeatpy.HTMLRequests import SearchAuthToken

CHALLENGE_HTML = (
    "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\" />"
    "<title>Client Challenge</title></head><body><h1>JavaScript is disabled</h1>"
    "<p>Please enable JavaScript to proceed.</p></body></html>"
)


class FakeResponse:
    def __init__(self, text, content_type):
        self.text = text
        self.headers = {"Content-Type": content_type}
        self.status_code = 200

    def json(self):
        return json.loads(self.text)  # raises like requests on HTML


def test_challenge_html_does_not_raise():
    resp = FakeResponse(CHALLENGE_HTML, "text/html; charset=utf-8")
    token = SearchAuthToken().extract_auth_token_from_response(resp)
    assert token.auth_token is None


def test_valid_json_still_extracts_token():
    body = json.dumps({"token": "abc123", "key": "k1", "val": "v1"})
    resp = FakeResponse(body, "application/json")
    token = SearchAuthToken().extract_auth_token_from_response(resp)
    assert token.auth_token == "abc123"
    assert token.auth_key == "k1"
    assert token.auth_value == "v1"


def test_non_dict_json_does_not_raise():
    resp = FakeResponse(json.dumps(["not", "a", "dict"]), "application/json")
    token = SearchAuthToken().extract_auth_token_from_response(resp)
    assert token.auth_token is None
