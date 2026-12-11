import json
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from howlongtobeatpy import HowLongToBeat
from howlongtobeatpy.HTMLRequests import HTMLRequests

pytestmark = pytest.mark.unit


class _AsyncContextManagerMock:
    def __init__(self, value):
        self.value = value

    async def __aenter__(self):
        return self.value

    async def __aexit__(self, exc_type, exc, tb):
        return False


class TestUnitHowLongToBeat(IsolatedAsyncioTestCase):

    def setUp(self):
        self._saved_state = (
            HTMLRequests.SEARCH_URL,
            HTMLRequests.SEARCH_INFO_TTL_SECONDS,
            HTMLRequests.CACHED_SEARCH_INFO,
            HTMLRequests.CACHED_SEARCH_INFO_TIME,
        )
        HTMLRequests._clear_cached_search_info()
        HTMLRequests.CACHED_SEARCH_INFO_TIME = 0.0
        HTMLRequests.SEARCH_INFO_TTL_SECONDS = 3600
        HTMLRequests.SEARCH_URL = HTMLRequests.BASE_URL + "api/s/"

    def tearDown(self):
        (
            HTMLRequests.SEARCH_URL,
            HTMLRequests.SEARCH_INFO_TTL_SECONDS,
            HTMLRequests.CACHED_SEARCH_INFO,
            HTMLRequests.CACHED_SEARCH_INFO_TIME,
        ) = self._saved_state

    def test_constructor_ttl_configuration(self):
        HowLongToBeat(input_search_info_ttl=120)
        self.assertEqual(120, HTMLRequests.SEARCH_INFO_TTL_SECONDS)

        # Passing None leaves SEARCH_INFO_TTL_SECONDS unchanged
        HowLongToBeat(input_search_info_ttl=None)
        self.assertEqual(120, HTMLRequests.SEARCH_INFO_TTL_SECONDS)

        HowLongToBeat(input_search_info_ttl=0)
        self.assertEqual(0, HTMLRequests.SEARCH_INFO_TTL_SECONDS)

    def test_sync_search_with_cache_zero_re_requests_endpoint_every_time(self):
        home_resp = MagicMock(status_code=200, text='<script src="/_next/static/chunks/app.js"></script>')
        chunk_resp = MagicMock(status_code=200, text='fetch("/api/find", { method: "POST" })')
        token_resp = MagicMock(status_code=200, text='{"token":"t"}')
        token_resp.json.return_value = {"token": "t", "hpKey": "k", "hpVal": "v"}
        search_payload = json.dumps({"data": [{"game_id": 42818, "game_name": "Celeste"}]})

        mock_session = MagicMock()
        mock_session.get.side_effect = [
            home_resp, chunk_resp, token_resp,
            home_resp, chunk_resp, token_resp,
        ]
        mock_session.post.return_value = MagicMock(status_code=200, text=search_payload)

        hltb_no_cache = HowLongToBeat(input_search_info_ttl=0)
        with patch.object(HTMLRequests, "_get_session", return_value=mock_session):
            first_results = hltb_no_cache.search("Celeste")
            second_results = hltb_no_cache.search("Celeste")

        self.assertEqual(1, len(first_results))
        self.assertEqual(1, len(second_results))
        # Both searches fetched homepage + JS chunk + auth token (3 + 3 = 6 GETs)
        self.assertEqual(6, mock_session.get.call_count)
        self.assertEqual(2, mock_session.post.call_count)

    async def test_async_search_with_cache_zero_re_requests_endpoint_every_time(self):
        def make_get_sequence():
            return [
                _AsyncContextManagerMock(
                    MagicMock(status=200, text=AsyncMock(return_value='<script src="/_next/static/chunks/app.js"></script>'))
                ),
                _AsyncContextManagerMock(
                    MagicMock(status=200, text=AsyncMock(return_value='fetch("/api/find", { method: "POST" })'))
                ),
                _AsyncContextManagerMock(
                    MagicMock(status=200, json=AsyncMock(return_value={"token": "t", "hpKey": "k", "hpVal": "v"}))
                ),
            ]

        search_payload = json.dumps({"data": [{"game_id": 42818, "game_name": "Celeste"}]})
        mock_session = MagicMock()
        mock_session.get.side_effect = make_get_sequence() + make_get_sequence()
        mock_session.post.return_value = _AsyncContextManagerMock(
            MagicMock(status=200, text=AsyncMock(return_value=search_payload))
        )

        hltb_no_cache = HowLongToBeat(input_search_info_ttl=0)
        with patch(
            "howlongtobeatpy.HTMLRequests.aiohttp.ClientSession",
            return_value=_AsyncContextManagerMock(mock_session),
        ):
            first_results = await hltb_no_cache.async_search("Celeste")
            second_results = await hltb_no_cache.async_search("Celeste")

        self.assertEqual(1, len(first_results))
        self.assertEqual(1, len(second_results))
        # Both async searches fetched homepage + JS chunk + auth token (3 + 3 = 6 GETs)
        self.assertEqual(6, mock_session.get.call_count)
        self.assertEqual(2, mock_session.post.call_count)

    def test_sync_search_and_search_from_id_error_branches(self):
        hltb = HowLongToBeat()

        # search(): web request fails -> returns None
        with patch.object(HTMLRequests, "send_web_request", return_value=None):
            self.assertIsNone(hltb.search("Celeste"))

        # search_from_id(): title found, but web request fails -> returns None
        with patch.object(HTMLRequests, "get_game_title", return_value="Celeste"), \
             patch.object(HTMLRequests, "send_web_request", return_value=None):
            self.assertIsNone(hltb.search_from_id(42818))

        # search_from_id(): title found & search succeeds, but target ID is missing -> returns None
        mismatched_json = json.dumps({"data": [{"game_id": 11111, "game_name": "Celeste Classic"}]})
        with patch.object(HTMLRequests, "get_game_title", return_value="Celeste"), \
             patch.object(HTMLRequests, "send_web_request", return_value=mismatched_json):
            self.assertIsNone(hltb.search_from_id(42818))

        # search_from_id(): duplicate matching IDs (len != 1) -> returns None
        duplicate_json = json.dumps({
            "data": [
                {"game_id": 42818, "game_name": "Celeste"},
                {"game_id": 42818, "game_name": "Celeste"},
            ]
        })
        with patch.object(HTMLRequests, "get_game_title", return_value="Celeste"), \
             patch.object(HTMLRequests, "send_web_request", return_value=duplicate_json):
            self.assertIsNone(hltb.search_from_id(42818))

    async def test_async_search_and_search_from_id_error_branches(self):
        hltb = HowLongToBeat()

        # async_search(): web request fails -> returns None
        with patch.object(HTMLRequests, "send_async_web_request", AsyncMock(return_value=None)):
            self.assertIsNone(await hltb.async_search("Celeste"))

        # async_search_from_id(): title found, but web request fails -> returns None
        with patch.object(HTMLRequests, "async_get_game_title", AsyncMock(return_value="Celeste")), \
             patch.object(HTMLRequests, "send_async_web_request", AsyncMock(return_value=None)):
            self.assertIsNone(await hltb.async_search_from_id(42818))

        # async_search_from_id(): title found & search succeeds, but target ID is missing -> returns None
        empty_json = json.dumps({"data": []})
        with patch.object(HTMLRequests, "async_get_game_title", AsyncMock(return_value="Celeste")), \
             patch.object(HTMLRequests, "send_async_web_request", AsyncMock(return_value=empty_json)):
            self.assertIsNone(await hltb.async_search_from_id(42818))
