import unittest
import urllib.error

from tests.helpers import FakeTransport, error, ok
from wot_toolset.api import ApiError, WotApi, chunks


def make(handler, **kwargs):
    transport = FakeTransport(handler)
    return WotApi("app-1", "eu", "de", transport=transport, sleep=lambda s: None, **kwargs), transport


class ApiTest(unittest.TestCase):

    def test_url_has_host_of_realm_and_joins_lists(self):
        api = WotApi("app-1", "na", "en")
        url = api.url("encyclopedia/vehicles", {"tank_id": [1, 2, 3], "skip": None})
        self.assertTrue(url.startswith("https://api.worldoftanks.com/wot/encyclopedia/vehicles/?"))
        self.assertIn("tank_id=1%2C2%2C3", url)
        self.assertIn("application_id=app-1", url)
        self.assertNotIn("skip", url)

    def test_unknown_realm_and_missing_id_are_rejected(self):
        with self.assertRaises(ApiError):
            WotApi("app-1", "moon")
        with self.assertRaises(ApiError) as caught:
            WotApi("")
        self.assertEqual(str(caught.exception), "APPLICATION_ID_NOT_SPECIFIED")

    def test_data_is_unwrapped(self):
        api, _ = make(lambda m, p: ok({"x": 1}))
        self.assertEqual(api.data("account/info"), {"x": 1})

    def test_api_error_carries_message_code_and_field(self):
        api, transport = make(lambda m, p: error("INVALID_ACCESS_TOKEN", 407, "access_token"))
        with self.assertRaises(ApiError) as caught:
            api.data("tanks/stats")
        self.assertEqual(caught.exception.message, "INVALID_ACCESS_TOKEN")
        self.assertEqual(caught.exception.code, 407)
        self.assertEqual(caught.exception.field, "access_token")
        self.assertTrue(caught.exception.is_auth_error)
        self.assertEqual(len(transport.requests), 1, "a wrong token must not be retried")

    def test_rate_limit_is_retried_then_succeeds(self):
        answers = [error("REQUEST_LIMIT_EXCEEDED", 407), error("SOURCE_NOT_AVAILABLE", 504), ok([1])]
        api, transport = make(lambda m, p: answers.pop(0))
        self.assertEqual(api.data("tanks/stats"), [1])
        self.assertEqual(len(transport.requests), 3)

    def test_rate_limit_gives_up_after_retries(self):
        api, transport = make(lambda m, p: error("REQUEST_LIMIT_EXCEEDED", 407))
        with self.assertRaises(ApiError) as caught:
            api.call("tanks/stats", retries=2)
        self.assertEqual(str(caught.exception), "REQUEST_LIMIT_EXCEEDED")
        self.assertEqual(len(transport.requests), 3)

    def test_network_failure_becomes_api_error(self):
        def broken(url, body, timeout):
            raise urllib.error.URLError("no route")
        api = WotApi("app-1", transport=broken, sleep=lambda s: None)
        with self.assertRaises(ApiError) as caught:
            api.call("tanks/stats", retries=1)
        self.assertTrue(str(caught.exception).startswith("NETWORK_ERROR"))

    def test_garbage_response_becomes_api_error(self):
        api = WotApi("app-1", transport=lambda u, b, t: b"<html>oops", sleep=lambda s: None)
        with self.assertRaises(ApiError) as caught:
            api.call("tanks/stats", retries=0)
        self.assertEqual(str(caught.exception), "INVALID_RESPONSE")

    def test_post_sends_parameters_in_the_body_not_the_url(self):
        api, transport = make(lambda m, p: ok({"access_token": "new", "account_id": 1, "expires_at": 2}))
        api.prolongate("secret-token")
        request = transport.requests[0]
        self.assertTrue(request["post"])
        self.assertNotIn("secret-token", request["url"])
        self.assertEqual(request["params"]["access_token"], "secret-token")

    def test_paged_walks_all_pages(self):
        pages = {1: ok(["a"], page_total=3), 2: ok(["b"], page_total=3), 3: ok(["c"], page_total=3)}
        api, transport = make(lambda m, p: pages[int(p["page_no"])])
        self.assertEqual(list(api.paged("encyclopedia/provisions")), [["a"], ["b"], ["c"]])
        self.assertEqual(len(transport.requests), 3)

    def test_login_url_points_to_wargaming_and_carries_redirect(self):
        api = WotApi("app-1", "eu")
        url = api.login_url("http://127.0.0.1:8765/auth/callback/abc")
        self.assertTrue(url.startswith("https://api.worldoftanks.eu/wot/auth/login/?"))
        self.assertIn("redirect_uri=http%3A%2F%2F127.0.0.1%3A8765%2Fauth%2Fcallback%2Fabc", url)

    def test_chunks_split_at_the_api_limit(self):
        parts = list(chunks(range(250)))
        self.assertEqual([len(p) for p in parts], [100, 100, 50])


if __name__ == "__main__":
    unittest.main()
