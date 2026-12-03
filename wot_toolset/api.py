"""Minimal client for the Wargaming.net Public API (World of Tanks section).

Reference: https://developers.wargaming.net/reference/all/wot/

Only the standard library is used. Every call needs an ``application_id``
from https://developers.wargaming.net/applications/ ; methods that return
private data additionally need an ``access_token`` from the login flow.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Iterable, Iterator, Optional

from .config import REALMS

# A standalone application may send 10 requests per second (per IP).
MIN_REQUEST_INTERVAL = 0.12
# The API accepts at most 100 ids per list parameter.
MAX_IDS_PER_CALL = 100
RETRYABLE_ERRORS = {"REQUEST_LIMIT_EXCEEDED", "SOURCE_NOT_AVAILABLE"}
USER_AGENT = "wot-toolset/1.0 (+https://github.com/dkrautschick/wot_api_scripts)"


class ApiError(Exception):
    """The API answered with ``status: error`` or could not be reached."""

    def __init__(self, message: str, code: Optional[int] = None, field: Optional[str] = None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.field = field

    @property
    def is_auth_error(self) -> bool:
        return self.message in ("INVALID_ACCESS_TOKEN", "AUTH_EXPIRED", "AUTH_CANCEL", "AUTH_ERROR")

    def __str__(self) -> str:
        return self.message


def chunks(values: Iterable[Any], size: int = MAX_IDS_PER_CALL) -> Iterator[list]:
    batch: list = []
    for value in values:
        batch.append(value)
        if len(batch) == size:
            yield batch
            batch = []
    if batch:
        yield batch


def _default_transport(url: str, body: Optional[bytes], timeout: float) -> bytes:
    request = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


class WotApi:
    """Calls ``https://<host>/wot/<method>/`` and unwraps the response."""

    def __init__(
        self,
        application_id: str,
        realm: str = "eu",
        language: str = "en",
        transport: Optional[Callable[[str, Optional[bytes], float], bytes]] = None,
        timeout: float = 20.0,
        sleep: Callable[[float], None] = time.sleep,
    ):
        if not application_id:
            raise ApiError("APPLICATION_ID_NOT_SPECIFIED")
        if realm not in REALMS:
            raise ApiError("UNKNOWN_REALM")
        self.application_id = application_id
        self.realm = realm
        self.language = language
        self.timeout = timeout
        self._transport = transport or _default_transport
        self._sleep = sleep
        self._last_request = 0.0

    @property
    def base_url(self) -> str:
        return "https://%s/wot" % REALMS[self.realm]

    def url(self, method: str, params: Optional[dict] = None) -> str:
        """Full request URL for ``method`` (e.g. ``"tanks/stats"``)."""
        query = {"application_id": self.application_id}
        for key, value in (params or {}).items():
            if value is None:
                continue
            if isinstance(value, (list, tuple, set)):
                value = ",".join(str(v) for v in value)
            query[key] = value
        return "%s/%s/?%s" % (self.base_url, method.strip("/"), urllib.parse.urlencode(query))

    def call(self, method: str, params: Optional[dict] = None, post: bool = False, retries: int = 3) -> dict:
        """Run one API method and return the whole envelope (``data`` and ``meta``).

        Raises ApiError for transport problems and for ``status: error``.
        """
        url = self.url(method, params)
        body = None
        if post:
            # POST carries the parameters in the body instead of the URL.
            url, _, query = url.partition("?")
            body = query.encode("ascii")

        attempt = 0
        while True:
            attempt += 1
            wait = MIN_REQUEST_INTERVAL - (time.monotonic() - self._last_request)
            if wait > 0:
                self._sleep(wait)
            self._last_request = time.monotonic()
            try:
                raw = self._transport(url, body, self.timeout)
                envelope = json.loads(raw.decode("utf-8"))
            except urllib.error.HTTPError as exc:
                error = ApiError("HTTP_%s" % exc.code, code=exc.code)
            except (urllib.error.URLError, OSError) as exc:
                error = ApiError("NETWORK_ERROR: %s" % getattr(exc, "reason", exc))
            except ValueError:
                error = ApiError("INVALID_RESPONSE")
            else:
                if isinstance(envelope, dict) and envelope.get("status") == "ok":
                    return envelope
                details = envelope.get("error") if isinstance(envelope, dict) else None
                details = details if isinstance(details, dict) else {}
                error = ApiError(
                    str(details.get("message") or "UNKNOWN_ERROR"),
                    code=details.get("code"),
                    field=details.get("field"),
                )
                if error.message not in RETRYABLE_ERRORS:
                    raise error
            if attempt > retries:
                raise error
            self._sleep(0.5 * attempt)

    def data(self, method: str, params: Optional[dict] = None, post: bool = False) -> Any:
        return self.call(method, params, post=post).get("data")

    def paged(self, method: str, params: Optional[dict] = None, limit: int = 100) -> Iterator[Any]:
        """Yield the ``data`` of every page of a paginated method."""
        page = 1
        while True:
            query = dict(params or {})
            query.update({"limit": limit, "page_no": page})
            envelope = self.call(method, query)
            yield envelope.get("data")
            meta = envelope.get("meta") or {}
            if page >= int(meta.get("page_total") or 1):
                return
            page += 1

    # -- login ------------------------------------------------------------
    def login_url(self, redirect_uri: str) -> str:
        """Address of the Wargaming.net ID login page.

        After a successful login Wargaming redirects the browser to
        ``redirect_uri`` and appends status, access_token, nickname,
        account_id and expires_at.
        """
        return self.url("auth/login", {"redirect_uri": redirect_uri, "display": "page", "nofollow": 0})

    def prolongate(self, access_token: str) -> dict:
        """Exchange a token for a fresh one; returns access_token, account_id, expires_at."""
        return self.data("auth/prolongate", {"access_token": access_token}, post=True)

    def logout(self, access_token: str) -> None:
        self.call("auth/logout", {"access_token": access_token}, post=True)
