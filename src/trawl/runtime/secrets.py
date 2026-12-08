"""Source settings from Secrets Manager, cached per container.

Some settings are sensitive (proxy URLs, client headers a site may rotate).
`TRAWL_SOURCE_SECRETS_ARN` names a JSON secret shaped like the config's
`sources:` block; it is merged over the file config. Values are cached for
`TTL_SECONDS` so a rotation propagates without a deploy.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any

TTL_SECONDS = 300.0
_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def source_secrets(arn: str | None = None, *, client: Any = None) -> dict[str, dict[str, Any]]:
    arn = arn or os.environ.get("TRAWL_SOURCE_SECRETS_ARN")
    if not arn:
        return {}
    cached = _cache.get(arn)
    if cached and time.monotonic() - cached[0] < TTL_SECONDS:
        return cached[1]
    if client is None:
        import boto3

        client = boto3.client("secretsmanager")
    value = json.loads(client.get_secret_value(SecretId=arn)["SecretString"])
    if not isinstance(value, dict) or not all(isinstance(v, dict) for v in value.values()):
        raise ValueError("source secrets must be a JSON object of {source: {setting: value}}")
    _cache[arn] = (time.monotonic(), value)
    return value
