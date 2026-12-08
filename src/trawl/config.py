"""trawl.yaml - what to scrape, how politely, and where to publish.

```yaml
landing: s3://my-landing-bucket          # or file:///abs/path; env TRAWL_LANDING_URI overrides
defaults: {posted_within_days: 7}        # settings every source sees
limits: {max_listings: 500, max_details: 150, detail_concurrency: 4}
rate_limits:
  default: {rate: 1.0, burst: 2}
  hosts: {linkedin.com: {rate: 0.4, burst: 1}}
sources:                                 # per-source settings
  naukri: {headers: {appid: "109"}}
  indeed: {domain: in.indeed.com, prefer_browser: true}
searches:
  - sources: [linkedin, naukri]
    terms: [site engineer, quantity surveyor]
    locations: [Pune, Mumbai]
boards:
  - url: https://boards.greenhouse.io/acmeinfra
    employer: Acme Infra
skills:                                  # extra vocabulary, merged with the default
  Tekla: [tekla structures]
```
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from trawl.errors import ConfigError


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Rate(_Model):
    rate: float = Field(gt=0)
    burst: int = Field(ge=1)


class RateLimits(_Model):
    default: Rate = Rate(rate=1.0, burst=2)
    hosts: dict[str, Rate] = {}


class LimitsConfig(_Model):
    max_pages: int | None = Field(default=None, ge=1)
    max_listings: int = Field(default=1000, ge=1)
    max_details: int = Field(default=200, ge=0)
    detail_concurrency: int = Field(default=4, ge=1, le=32)
    unit_concurrency: int = Field(default=4, ge=1, le=32)


class Search(_Model):
    sources: list[str] = Field(min_length=1)
    terms: list[str] = Field(min_length=1)
    locations: list[str | None] = [None]

    @field_validator("terms")
    @classmethod
    def _terms(cls, terms: list[str]) -> list[str]:
        cleaned = [" ".join(t.split()) for t in terms if t and t.strip()]
        if not cleaned:
            raise ValueError("at least one non-empty term")
        return cleaned


class Board(_Model):
    url: str = Field(pattern=r"^https?://")
    employer: str | None = None
    source: str | None = None


class Config(_Model):
    landing: str | None = None
    defaults: dict[str, Any] = {}
    limits: LimitsConfig = LimitsConfig()
    rate_limits: RateLimits = RateLimits()
    sources: dict[str, dict[str, Any]] = {}
    searches: list[Search] = []
    boards: list[Board] = []
    skills: dict[str, list[str]] = {}

    @property
    def landing_uri(self) -> str:
        uri = os.environ.get("TRAWL_LANDING_URI") or self.landing
        if not uri:
            raise ConfigError("no landing zone: set 'landing' in the config or TRAWL_LANDING_URI")
        return uri

    def source_settings(self) -> dict[str, dict[str, Any]]:
        return {"*": dict(self.defaults), **{k: dict(v) for k, v in self.sources.items()}}

    @classmethod
    def parse(cls, data: Any) -> Config:
        try:
            return cls.model_validate(data or {})
        except ValidationError as exc:
            raise ConfigError(f"invalid config:\n{exc}") from exc

    @classmethod
    def load(cls, path: str | Path) -> Config:
        try:
            text = Path(path).read_text()
        except OSError as exc:
            raise ConfigError(f"cannot read config {path}: {exc}") from exc
        try:
            return cls.parse(yaml.safe_load(text))
        except yaml.YAMLError as exc:
            raise ConfigError(f"{path} is not valid YAML: {exc}") from exc
