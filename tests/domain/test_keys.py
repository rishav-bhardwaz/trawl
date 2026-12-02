import pytest

from trawl.domain.keys import canonical_url, job_key


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://WWW.Example.com/jobs/1/", "https://example.com/jobs/1"),
        ("https://example.com/jobs/1?utm_source=x&b=2&a=1", "https://example.com/jobs/1?a=1&b=2"),
        ("https://example.com:443/jobs#apply", "https://example.com/jobs"),
        ("http://example.com:8080/x", "http://example.com:8080/x"),
        (
            "https://in.linkedin.com/jobs/view/123?refId=abc&trackingId=def",
            "https://in.linkedin.com/jobs/view/123",
        ),
        (
            "https://boards.greenhouse.io/acme/jobs/9?gh_jid=9&gh_src=li",
            "https://boards.greenhouse.io/acme/jobs/9?gh_jid=9",
        ),
        ("https://example.com", "https://example.com/"),
    ],
)
def test_canonical_url(raw, expected):
    assert canonical_url(raw) == expected


def test_external_id_wins_over_url():
    assert job_key("lever", "abc", "https://a.example/1") == job_key(
        "lever", "abc", "https://b.example/2"
    )


def test_url_noise_does_not_change_the_key():
    a = job_key("web", None, "https://acme.com/careers/eng?utm_medium=email")
    b = job_key("web", "  ", "https://www.acme.com/careers/eng/")
    assert a == b
    assert len(a) == 64


def test_source_is_part_of_identity():
    assert job_key("lever", "1", "u") != job_key("ashby", "1", "u")
