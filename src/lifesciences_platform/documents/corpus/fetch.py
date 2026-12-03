"""HTTPS GET with a host allow-list, a size cap and a few retries (standard library only).

Everything that needs the network takes a `Fetcher` argument, so tests pass a fake one.
"""

import http.client
import time
import urllib.error
import urllib.request
from typing import Protocol
from urllib.parse import urlsplit

ALLOWED_HOSTS = frozenset({"pmc-oa-opendata.s3.amazonaws.com", "api.crossref.org"})
USER_AGENT = "lifesciences-platform-corpus/0.1"  # deliberately carries no personal contact
TIMEOUT_SECONDS = 60
ATTEMPTS = 3


class FetchError(Exception):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class Fetcher(Protocol):
    def __call__(self, url: str, max_bytes: int) -> bytes:
        """Return the body of `url`, or raise FetchError."""
        ...


def _require_allowed(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS:
        raise FetchError(f"refused to fetch from an unexpected address: {url}")


def https_fetch(url: str, max_bytes: int) -> bytes:
    _require_allowed(url)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                _require_allowed(response.geturl())  # a redirect must not leave the list
                body: bytes = response.read(max_bytes + 1)
            break
        except urllib.error.HTTPError as error:
            retryable = error.code == 429 or error.code >= 500
            if not retryable or attempt == ATTEMPTS:
                raise FetchError(f"HTTP {error.code} from {url}", status=error.code) from error
        except (OSError, http.client.HTTPException) as error:  # includes URLError and timeouts
            if attempt == ATTEMPTS:
                raise FetchError(f"could not fetch {url}: {error}") from error
        time.sleep(2**attempt)
    if len(body) > max_bytes:
        raise FetchError(f"response from {url} is larger than {max_bytes} bytes")
    return body
