"""trawl's failure vocabulary.

The distinction that matters most is *who should act*:

* `Blocked`             - the site refused us. Retrying now makes it worse.
* `TransientFetchError` - the network or the site hiccuped; retries ran out.
* `PermanentFetchError` - the request itself is wrong (404, 410).
* `SourceBroken`        - we got a page, but not the shape we parse. The site
                          changed; a human must update the source plugin.
"""

from __future__ import annotations


class TrawlError(Exception):
    """Base class for deliberate trawl failures."""


class ConfigError(TrawlError):
    pass


class UnknownSource(TrawlError, LookupError):
    pass


class FetchError(TrawlError):
    def __init__(self, url: str, message: str) -> None:
        super().__init__(f"{message} ({url})")
        self.url = url


class Blocked(FetchError):
    def __init__(self, url: str, reason: str, status: int | None = None) -> None:
        super().__init__(url, f"blocked: {reason}")
        self.reason = reason
        self.status = status


class TransientFetchError(FetchError):
    pass


class PermanentFetchError(FetchError):
    def __init__(self, url: str, status: int) -> None:
        super().__init__(url, f"HTTP {status}")
        self.status = status


class SourceBroken(TrawlError):
    """The response did not have the structure the source plugin expects."""
