import pytest

from trawl.fetch.detect import BlockDetector


@pytest.fixture
def detect():
    return BlockDetector()


@pytest.mark.parametrize("status", [401, 403, 999])
def test_block_statuses(detect, status):
    assert detect.inspect(status=status, url="https://x.com", body="").blocked


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ("<html><title>Just a moment...</title>", "cloudflare challenge"),
        ('<div id="px-captcha"></div>', "perimeterx captcha"),
        ('<script src="https://geo.captcha-delivery.com/c.js">', "datadome captcha"),
        ("Our systems have detected unusual traffic from your network", "human verification"),
    ],
)
def test_challenge_pages_served_as_200(detect, body, reason):
    verdict = detect.inspect(status=200, url="https://x.com/jobs", body=body)
    assert verdict.blocked
    assert verdict.reason == reason


def test_redirect_to_auth_wall(detect):
    verdict = detect.inspect(
        status=200,
        url="https://www.linkedin.com/authwall?trk=x",
        requested_url="https://www.linkedin.com/jobs/view/1",
        body="<html>",
    )
    assert verdict.blocked
    assert "login" in verdict.reason


def test_normal_page_with_recaptcha_on_apply_form_is_not_a_block(detect):
    body = (
        '<html><title>Site Engineer</title><script src="https://www.google.com/recaptcha/api.js">'
    )
    assert not detect.inspect(status=200, url="https://x.com/jobs/1", body=body).blocked


def test_markers_far_down_a_large_page_are_ignored(detect):
    body = "<p>ok</p>" * 5000 + "just a moment... cf-chl-"
    assert not detect.inspect(status=200, url="https://x.com", body=body).blocked


def test_extra_markers():
    detect = BlockDetector({"naukri recaptcha": r"recaptcha required"})
    assert (
        detect.inspect(status=200, url="u", body='{"message":"recaptcha required"}').reason
        == "naukri recaptcha"
    )
