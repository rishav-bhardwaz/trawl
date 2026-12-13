# Writing a source

A source is a class with a name, a family, the unit kinds it runs, and one
required method. Everything else - paging limits, incremental stops, deadlines,
detail budgets, deduplication, normalisation, publishing - is the pipeline's job.

```python
from trawl.domain.listing import Family, Listing
from trawl.domain.units import UnitKind, WorkUnit
from trawl.sources.base import Page, Source, SourceContext, require


class Teamtailor(Source):
    name = "teamtailor"
    family = Family.ATS
    kinds = frozenset({UnitKind.BOARD})

    def handles(self, url: str) -> bool:  # routes board URLs here
        return ".teamtailor.com" in url

    async def page(self, unit: WorkUnit, cursor: str | None, ctx: SourceContext) -> Page:
        page_no = int(cursor or 1)
        data = await ctx.fetcher.get_json(
            f"{require(unit, 'url')}/jobs.json", params={"page": page_no}
        )
        listings = tuple(
            Listing(
                source=self.name,
                family=self.family,
                external_id=str(job["id"]),
                url=job["url"],
                title=job["title"],
                detail_ref=job["url"],
            )
            for job in data["jobs"]
        )
        return Page(listings=listings, next_cursor=str(page_no + 1) if data.get("next") else None)

    async def detail(self, listing: Listing, ctx: SourceContext) -> Listing:  # optional
        html = (await ctx.pages.page(listing.detail_ref)).text
        return listing.with_detail(description=...)
```

Register it in your package's `pyproject.toml`:

```toml
[project.entry-points."trawl.sources"]
teamtailor = "trawl_teamtailor:Teamtailor"
```

`trawl sources` lists it, `trawl detect <url>` routes to it, and `trawl try
teamtailor <url>` dry-runs it.

## Rules

- **Identity is decided by the card.** `job_key` comes from `source`,
  `external_id` and `url`; `with_detail()` refuses to change them. Prefer the
  site's own id - URLs are canonicalised, but ids are more stable.
- **Raise, don't return empty.** If the response is not the shape you parse,
  raise `SourceBroken`. If the site refused you in a way the fetcher could not
  see (a JSON `{"error": "captcha"}`), raise `Blocked`. An empty `Page` must
  mean "there really are no more results".
- **Cursors are opaque strings.** Offsets, page numbers, tokens - whatever the
  site uses. Return `None` when there is no next page.
- **Set `ordered_by_recency`** only if results are newest-first; the executor
  will then stop at the first page with nothing new.
- **Put descriptions in `detail`** when they cost a request per listing, and
  set `detail_ref` on the card. Only new listings are ever enriched.
- **Extract, don't infer.** Fill what the site states. Work mode, employment
  type, experience, country and skills are inferred later by the normaliser.
- **Settings** come from `ctx.setting(name, default)`, configured under
  `sources.<name>` in `trawl.yaml` or the Secrets Manager secret.

## Testing

Record a response into `tests/sources/fixtures/` (trim it, and replace real
company data), mock it with `respx`, and assert on the listings. The shared
`ctx` fixture and `collect()` helper in `tests/sources/conftest.py` page through
a unit the way the executor does.
