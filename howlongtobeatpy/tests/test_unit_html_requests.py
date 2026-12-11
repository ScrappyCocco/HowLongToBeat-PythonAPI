import json
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
import requests

from howlongtobeatpy.HTMLRequests import (
    HTMLRequests,
    SearchAuthToken,
    SearchInformations,
    SearchModifiers,
)

pytestmark = pytest.mark.unit


class _AsyncContextManagerMock:
    """Helper to mock async context managers (`async with ... as value:`)."""

    def __init__(self, value):
        self.value = value

    async def __aenter__(self):
        return self.value

    async def __aexit__(self, exc_type, exc, tb):
        return False


class _HTMLRequestsStateMixin:
    """Saves and restores HTMLRequests class-level state around each unit test."""

    def _save_state(self):
        self._saved_state = (
            HTMLRequests.BASE_URL,
            HTMLRequests.SEARCH_URL,
            HTMLRequests.SEARCH_INFO_TTL_SECONDS,
            HTMLRequests.CACHED_SEARCH_INFO,
            HTMLRequests.CACHED_SEARCH_INFO_TIME,
            HTMLRequests.CACHED_REQUEST_SESSION,
        )
        HTMLRequests._clear_cached_search_info()
        HTMLRequests.CACHED_SEARCH_INFO_TIME = 0.0
        HTMLRequests.SEARCH_INFO_TTL_SECONDS = 3600
        HTMLRequests.SEARCH_URL = HTMLRequests.BASE_URL + "api/s/"

    def _restore_state(self):
        (
            HTMLRequests.BASE_URL,
            HTMLRequests.SEARCH_URL,
            HTMLRequests.SEARCH_INFO_TTL_SECONDS,
            HTMLRequests.CACHED_SEARCH_INFO,
            HTMLRequests.CACHED_SEARCH_INFO_TIME,
            HTMLRequests.CACHED_REQUEST_SESSION,
        ) = self._saved_state


class TestUnitHTMLRequests(TestCase, _HTMLRequestsStateMixin):

    def setUp(self):
        self._save_state()

    def tearDown(self):
        self._restore_state()

    def test_search_informations_regex_and_base_url_variants(self):
        # Standard double-quoted POST fetch
        info = SearchInformations('fetch("/api/search/site", { method: "POST" })')
        self.assertEqual("api/search/site", info.search_url)

        # Single quotes, trailing slash, query string, multiline object, lowercase post
        js_variant = "fetch('/api/finder/v2/?foo=bar', {\n  mode: 'cors',\n  method: 'post'\n})"
        self.assertEqual("api/finder/v2", SearchInformations(js_variant).search_url)

        # GET fetch or unrelated JS must return None
        self.assertIsNone(SearchInformations('fetch("/api/search", { method: "GET" })').search_url)
        self.assertIsNone(SearchInformations("console.log('nothing here');").search_url)

        # When BASE_URL does not end with '/', leading '/' is preserved
        with patch.object(HTMLRequests, "BASE_URL", "https://howlongtobeat.com"):
            info_no_slash = SearchInformations('fetch("/api/find", { method: "POST" })')
            self.assertEqual("/api/find", info_no_slash.search_url)

    def test_search_auth_token_extraction(self):
        mock_response = MagicMock(spec=requests.Response)
        mock_response.json.return_value = {
            "token": "tok_xyz",
            "hpKey": "secret_key",
            "hpVal": "secret_val",
            "unrelated": "ignored",
        }
        auth = SearchAuthToken().extract_auth_token_from_response(mock_response)
        self.assertEqual("tok_xyz", auth.auth_token)
        self.assertEqual("secret_key", auth.auth_key)
        self.assertEqual("secret_val", auth.auth_value)

        # Empty JSON leaves attributes as None
        empty_auth = SearchAuthToken().extract_auth_token_from_json({})
        self.assertIsNone(empty_auth.auth_token)
        self.assertIsNone(empty_auth.auth_key)
        self.assertIsNone(empty_auth.auth_value)

    def test_headers_and_payload_generation_for_all_modifiers(self):
        # Without auth_struct
        headers_no_auth = HTMLRequests._get_search_request_headers(None, "TestAgent/1.0")
        self.assertEqual("TestAgent/1.0", headers_no_auth["User-Agent"])
        self.assertNotIn("x-auth-token", headers_no_auth)

        payload_no_auth = json.loads(
            HTMLRequests._get_search_request_data("Half Life", SearchModifiers.NONE, 2, None)
        )
        self.assertEqual(["Half", "Life"], payload_no_auth["searchTerms"])
        self.assertEqual(2, payload_no_auth["searchPage"])
        self.assertEqual("", payload_no_auth["searchOptions"]["games"]["modifier"])

        # With auth_struct and every SearchModifiers value
        auth = SearchAuthToken().extract_auth_token_from_json(
            {"token": "t1", "hpKey": "k1", "hpVal": "v1"}
        )
        headers_auth = HTMLRequests._get_search_request_headers(auth, "TestAgent/1.0")
        self.assertEqual("t1", headers_auth["x-auth-token"])
        self.assertEqual("k1", headers_auth["x-hp-key"])
        self.assertEqual("v1", headers_auth["x-hp-val"])

        expected_modifiers = {
            SearchModifiers.NONE: "",
            SearchModifiers.ISOLATE_DLC: "only_dlc",
            SearchModifiers.ISOLATE_MODS: "only_mods",
            SearchModifiers.ISOLATE_HACKS: "only_hacks",
            SearchModifiers.HIDE_DLC: "hide_dlc",
        }
        for modifier, expected_val in expected_modifiers.items():
            payload = json.loads(
                HTMLRequests._get_search_request_data("Doom", modifier, 1, auth)
            )
            self.assertEqual(expected_val, payload["searchOptions"]["games"]["modifier"])
            self.assertEqual("v1", payload["k1"])

    def test_get_session_creates_and_reuses_session(self):
        HTMLRequests.CACHED_REQUEST_SESSION = None
        first_session = HTMLRequests._get_session()
        self.assertIsInstance(first_session, requests.Session)
        second_session = HTMLRequests._get_session()
        self.assertIs(first_session, second_session)

    def test_search_info_cache_hit_ttl_expiry_zero_ttl_and_clear(self):
        self.assertIsNone(HTMLRequests._get_cached_search_info())

        info = SearchInformations('fetch("/api/find", { method: "POST" })')
        with patch("howlongtobeatpy.HTMLRequests.time.time", side_effect=[1000.0, 1500.0, 5000.0]):
            HTMLRequests._set_cached_search_info(info)
            # Within 3600s TTL -> hit
            self.assertIs(info, HTMLRequests._get_cached_search_info())
            # Past 3600s TTL -> expired (returns None)
            self.assertIsNone(HTMLRequests._get_cached_search_info())

        # TTL = 0 disables cache reads even when CACHED_SEARCH_INFO is set
        HTMLRequests._set_cached_search_info(info)
        HTMLRequests.SEARCH_INFO_TTL_SECONDS = 0
        self.assertIsNone(HTMLRequests._get_cached_search_info())

        # _clear_cached_search_info resets cached value
        HTMLRequests.SEARCH_INFO_TTL_SECONDS = 3600
        self.assertIs(info, HTMLRequests._get_cached_search_info())
        HTMLRequests._clear_cached_search_info()
        self.assertIsNone(HTMLRequests._get_cached_search_info())

    def test_cut_game_title_and_get_game_title(self):
        self.assertIsNone(HTMLRequests._cut_game_title(None))
        self.assertIsNone(HTMLRequests._cut_game_title(""))
        self.assertIsNone(HTMLRequests._cut_game_title("<html><head></head><body></body></html>"))
        self.assertIsNone(HTMLRequests._cut_game_title("<html><head><title></title></head></html>"))
        self.assertEqual(
            "A Way Out",
            HTMLRequests._cut_game_title(
                "<html><head><title>How long is A Way Out? | HowLongToBeat</title></head></html>"
            ),
        )

        mock_session = MagicMock()
        mock_session.get.return_value = MagicMock(
            status_code=200,
            text="<title>How long is Celeste? | HowLongToBeat</title>",
        )
        with patch.object(HTMLRequests, "_get_session", return_value=mock_session):
            self.assertEqual("Celeste", HTMLRequests.get_game_title(42818))

        mock_session.get.return_value = MagicMock(status_code=404, text="Not Found")
        with patch.object(HTMLRequests, "_get_session", return_value=mock_session):
            self.assertIsNone(HTMLRequests.get_game_title(99999999))

    def test_send_website_request_getcode_scraping_cache_and_failures(self):
        home_html = (
            '<html><head>'
            '<script>var inline = 1;</script>'
            '<script src="/other/script.js"></script>'
            '<script src="/_next/static/chunks/broken.js"></script>'
            '<script src="/_next/static/chunks/empty.js"></script>'
            '<script src="/_next/static/chunks/search.js"></script>'
            '</head></html>'
        )
        mock_session = MagicMock()
        mock_session.get.side_effect = [
            MagicMock(status_code=200, text=home_html),
            MagicMock(status_code=404, text=""),
            MagicMock(status_code=200, text="console.log('no search');"),
            MagicMock(status_code=200, text='fetch("/api/search/v2", { method: "POST" })'),
        ]

        with patch.object(HTMLRequests, "_get_session", return_value=mock_session):
            info = HTMLRequests.send_website_request_getcode(HTMLRequests.USER_AGENT)
            self.assertIsNotNone(info)
            self.assertEqual("api/search/v2", info.search_url)
            self.assertEqual(4, mock_session.get.call_count)

            # Second call with TTL > 0 returns cached info without extra HTTP requests
            cached_info = HTMLRequests.send_website_request_getcode(HTMLRequests.USER_AGENT)
            self.assertIs(info, cached_info)
            self.assertEqual(4, mock_session.get.call_count)

        # With cache TTL set to 0, endpoint is freshly requested again even when cache is populated
        HTMLRequests.SEARCH_INFO_TTL_SECONDS = 0
        mock_session.reset_mock()
        mock_session.get.side_effect = [
            MagicMock(status_code=200, text='<script src="/_next/static/chunks/s.js"></script>'),
            MagicMock(status_code=200, text='fetch("/api/fresh", { method: "POST" })'),
        ]
        with patch.object(HTMLRequests, "_get_session", return_value=mock_session):
            fresh_info = HTMLRequests.send_website_request_getcode(HTMLRequests.USER_AGENT)
            self.assertEqual("api/fresh", fresh_info.search_url)
            self.assertEqual(2, mock_session.get.call_count)

        # No matching search URL in any chunk -> returns None
        HTMLRequests._clear_cached_search_info()
        mock_session.get.side_effect = [
            MagicMock(status_code=200, text='<script src="/_next/static/chunks/s.js"></script>'),
            MagicMock(status_code=200, text="console.log('none');"),
        ]
        with patch.object(HTMLRequests, "_get_session", return_value=mock_session):
            self.assertIsNone(HTMLRequests.send_website_request_getcode(HTMLRequests.USER_AGENT))

        # Non-200 homepage -> returns None
        mock_session.get.side_effect = [MagicMock(status_code=503, text="")]
        with patch.object(HTMLRequests, "_get_session", return_value=mock_session):
            self.assertIsNone(HTMLRequests.send_website_request_getcode(HTMLRequests.USER_AGENT))

    def test_send_website_get_auth_token_urls_and_failure(self):
        mock_session = MagicMock()
        ok_resp = MagicMock(status_code=200, text='{"token":"t"}')
        ok_resp.json.return_value = {"token": "t", "hpKey": "k", "hpVal": "v"}
        mock_session.get.return_value = ok_resp

        with patch.object(HTMLRequests, "_get_session", return_value=mock_session):
            # Parsed search URL provided
            token = HTMLRequests.send_website_get_auth_token("api/find", HTMLRequests.USER_AGENT)
            self.assertEqual("t", token.auth_token)
            called_url = mock_session.get.call_args[0][0]
            self.assertEqual("https://howlongtobeat.com/api/find/init", called_url)

            # Fallback when parsed_search_url is None
            token_fallback = HTMLRequests.send_website_get_auth_token(None, HTMLRequests.USER_AGENT)
            self.assertEqual("t", token_fallback.auth_token)
            fallback_url = mock_session.get.call_args[0][0]
            self.assertEqual("https://howlongtobeat.com/api/s/init", fallback_url)

            # Non-200 response -> returns None
            mock_session.get.return_value = MagicMock(status_code=403, text="Forbidden")
            self.assertIsNone(HTMLRequests.send_website_get_auth_token("api/find", HTMLRequests.USER_AGENT))

    def test_send_web_request_success_fallback_and_bad_status(self):
        mock_session = MagicMock()
        mock_session.post.return_value = MagicMock(status_code=200, text='{"data": []}')
        info = SearchInformations('fetch("/api/find", { method: "POST" })')
        auth = SearchAuthToken().extract_auth_token_from_json({"token": "t", "hpKey": "k", "hpVal": "v"})

        # Normal 200 OK path
        with patch.object(HTMLRequests, "_get_session", return_value=mock_session), \
             patch.object(HTMLRequests, "send_website_request_getcode", return_value=info), \
             patch.object(HTMLRequests, "send_website_get_auth_token", return_value=auth) as mock_auth:
            res = HTMLRequests.send_web_request("Celeste")
            self.assertEqual('{"data": []}', res)
            mock_auth.assert_called_once_with("api/find", HTMLRequests.USER_AGENT)
            self.assertEqual("https://howlongtobeat.com/api/find", HTMLRequests.SEARCH_URL)

        # Fallback path when search_info_data is None + non-200 POST clears cached search info
        HTMLRequests._set_cached_search_info(info)
        mock_session.post.return_value = MagicMock(status_code=429, text="Too Many Requests")
        with patch.object(HTMLRequests, "_get_session", return_value=mock_session), \
             patch.object(HTMLRequests, "send_website_request_getcode", return_value=None), \
             patch.object(HTMLRequests, "send_website_get_auth_token", return_value=None) as mock_auth_fb:
            res_fail = HTMLRequests.send_web_request("Celeste")
            self.assertIsNone(res_fail)
            mock_auth_fb.assert_called_once_with(None, HTMLRequests.USER_AGENT)
            self.assertIsNone(HTMLRequests.CACHED_SEARCH_INFO)


class TestUnitAsyncHTMLRequests(IsolatedAsyncioTestCase, _HTMLRequestsStateMixin):

    def setUp(self):
        self._save_state()

    def tearDown(self):
        self._restore_state()

    async def test_async_get_game_title_success_and_failure(self):
        ok_resp = MagicMock(
            status=200,
            text=AsyncMock(return_value="<title>How long is Celeste? | HowLongToBeat</title>"),
        )
        mock_session = MagicMock()
        mock_session.get.return_value = _AsyncContextManagerMock(ok_resp)

        with patch(
            "howlongtobeatpy.HTMLRequests.aiohttp.ClientSession",
            return_value=_AsyncContextManagerMock(mock_session),
        ):
            self.assertEqual("Celeste", await HTMLRequests.async_get_game_title(42818))

        not_found_resp = MagicMock(status=404)
        mock_session.get.return_value = _AsyncContextManagerMock(not_found_resp)
        with patch(
            "howlongtobeatpy.HTMLRequests.aiohttp.ClientSession",
            return_value=_AsyncContextManagerMock(mock_session),
        ):
            self.assertIsNone(await HTMLRequests.async_get_game_title(99999999))

    async def test_async_send_website_request_getcode_cache_zero_ttl_and_failures(self):
        home_html = (
            '<script src="/_next/static/chunks/404.js"></script>'
            '<script src="/_next/static/chunks/empty.js"></script>'
            '<script src="/_next/static/chunks/main.js"></script>'
        )
        mock_session = MagicMock()
        mock_session.get.side_effect = [
            _AsyncContextManagerMock(MagicMock(status=200, text=AsyncMock(return_value=home_html))),
            _AsyncContextManagerMock(MagicMock(status=404)),
            _AsyncContextManagerMock(MagicMock(status=200, text=AsyncMock(return_value="var a = 1;"))),
            _AsyncContextManagerMock(
                MagicMock(status=200, text=AsyncMock(return_value='fetch("/api/async_find", { method: "POST" })'))
            ),
        ]

        info = await HTMLRequests.async_send_website_request_getcode(HTMLRequests.USER_AGENT, mock_session)
        self.assertIsNotNone(info)
        self.assertEqual("api/async_find", info.search_url)
        self.assertEqual(4, mock_session.get.call_count)

        # Cached hit when TTL > 0
        cached = await HTMLRequests.async_send_website_request_getcode(HTMLRequests.USER_AGENT, mock_session)
        self.assertIs(info, cached)
        self.assertEqual(4, mock_session.get.call_count)

        # TTL = 0 forces a fresh request even though CACHED_SEARCH_INFO is populated
        HTMLRequests.SEARCH_INFO_TTL_SECONDS = 0
        mock_session.reset_mock()
        mock_session.get.side_effect = [
            _AsyncContextManagerMock(
                MagicMock(status=200, text=AsyncMock(return_value='<script src="/_next/static/chunks/m.js"></script>'))
            ),
            _AsyncContextManagerMock(
                MagicMock(status=200, text=AsyncMock(return_value='fetch("/api/fresh_async", { method: "POST" })'))
            ),
        ]
        fresh = await HTMLRequests.async_send_website_request_getcode(HTMLRequests.USER_AGENT, mock_session)
        self.assertEqual("api/fresh_async", fresh.search_url)
        self.assertEqual(2, mock_session.get.call_count)

        # No chunk matches -> returns None
        HTMLRequests._clear_cached_search_info()
        mock_session.get.side_effect = [
            _AsyncContextManagerMock(
                MagicMock(status=200, text=AsyncMock(return_value='<script src="/_next/static/chunks/m.js"></script>'))
            ),
            _AsyncContextManagerMock(MagicMock(status=200, text=AsyncMock(return_value="var b = 2;"))),
        ]
        self.assertIsNone(await HTMLRequests.async_send_website_request_getcode(HTMLRequests.USER_AGENT, mock_session))

        # Homepage returns non-200 -> returns None
        mock_session.get.side_effect = [_AsyncContextManagerMock(MagicMock(status=503))]
        self.assertIsNone(await HTMLRequests.async_send_website_request_getcode(HTMLRequests.USER_AGENT, mock_session))

    async def test_async_send_website_get_auth_token_urls_and_failure(self):
        mock_session = MagicMock()
        ok_resp = MagicMock(
            status=200,
            json=AsyncMock(return_value={"token": "async_tok", "hpKey": "ak", "hpVal": "av"}),
        )
        mock_session.get.return_value = _AsyncContextManagerMock(ok_resp)

        token = await HTMLRequests.async_send_website_get_auth_token("api/find", HTMLRequests.USER_AGENT, mock_session)
        self.assertEqual("async_tok", token.auth_token)
        self.assertEqual("ak", token.auth_key)
        self.assertEqual("av", token.auth_value)
        self.assertEqual("https://howlongtobeat.com/api/find/init", mock_session.get.call_args[0][0])

        # Fallback URL when parsed_search_url is None
        token_fb = await HTMLRequests.async_send_website_get_auth_token(None, HTMLRequests.USER_AGENT, mock_session)
        self.assertEqual("async_tok", token_fb.auth_token)
        self.assertEqual("https://howlongtobeat.com/api/s/init", mock_session.get.call_args[0][0])

        # Non-200 failure -> returns None
        mock_session.get.return_value = _AsyncContextManagerMock(MagicMock(status=500))
        self.assertIsNone(
            await HTMLRequests.async_send_website_get_auth_token("api/find", HTMLRequests.USER_AGENT, mock_session)
        )

    async def test_send_async_web_request_success_fallback_and_bad_status(self):
        mock_session = MagicMock()
        mock_session.post.return_value = _AsyncContextManagerMock(
            MagicMock(status=200, text=AsyncMock(return_value='{"data": []}'))
        )
        info = SearchInformations('fetch("/api/find", { method: "POST" })')
        auth = SearchAuthToken().extract_auth_token_from_json({"token": "t", "hpKey": "k", "hpVal": "v"})

        with patch(
            "howlongtobeatpy.HTMLRequests.aiohttp.ClientSession",
            return_value=_AsyncContextManagerMock(mock_session),
        ), patch.object(
            HTMLRequests, "async_send_website_request_getcode", AsyncMock(return_value=info)
        ), patch.object(
            HTMLRequests, "async_send_website_get_auth_token", AsyncMock(return_value=auth)
        ) as mock_auth:
            res = await HTMLRequests.send_async_web_request("Celeste")
            self.assertEqual('{"data": []}', res)
            mock_auth.assert_awaited_once_with("api/find", HTMLRequests.USER_AGENT, mock_session)
            self.assertEqual("https://howlongtobeat.com/api/find", HTMLRequests.SEARCH_URL)

        # Fallback when search_info_data is None + non-200 POST clears cache
        HTMLRequests._set_cached_search_info(info)
        mock_session.post.return_value = _AsyncContextManagerMock(MagicMock(status=403))
        with patch(
            "howlongtobeatpy.HTMLRequests.aiohttp.ClientSession",
            return_value=_AsyncContextManagerMock(mock_session),
        ), patch.object(
            HTMLRequests, "async_send_website_request_getcode", AsyncMock(return_value=None)
        ), patch.object(
            HTMLRequests, "async_send_website_get_auth_token", AsyncMock(return_value=None)
        ) as mock_auth_fb:
            res_fail = await HTMLRequests.send_async_web_request("Celeste")
            self.assertIsNone(res_fail)
            mock_auth_fb.assert_awaited_once_with(None, HTMLRequests.USER_AGENT, mock_session)
            self.assertIsNone(HTMLRequests.CACHED_SEARCH_INFO)
