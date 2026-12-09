import json

import pytest

from trawl.domain.units import WorkUnit
from trawl.runtime import aws, queues, secrets
from trawl.sources.registry import SourceRegistry

CONFIG = """
landing: {landing}
searches:
  - sources: [linkedin, naukri]
    terms: [site engineer]
boards:
  - url: https://boards.greenhouse.io/acmeinfra
  - url: https://acme.example/careers
"""


class FakeSQS:
    def __init__(self, fail_once=()):
        self.sent = []
        self.fail_once = set(fail_once)

    def send_message_batch(self, QueueUrl, Entries):
        ok, failed = [], []
        for entry in Entries:
            if entry["Id"] in self.fail_once:
                self.fail_once.discard(entry["Id"])
                failed.append({"Id": entry["Id"], "SenderFault": False})
            else:
                ok.append({"Id": entry["Id"]})
                self.sent.append((QueueUrl, json.loads(entry["MessageBody"])))
        return {"Successful": ok, "Failed": failed}


@pytest.fixture
def env(tmp_path, monkeypatch):
    path = tmp_path / "trawl.yaml"
    path.write_text(CONFIG.format(landing=tmp_path.as_uri()))
    monkeypatch.setenv("TRAWL_CONFIG", str(path))
    for family in ("board", "ats", "web"):
        monkeypatch.setenv(f"TRAWL_QUEUE_{family.upper()}", f"https://sqs/{family}")
    return tmp_path


def test_plan_routes_units_by_family(env):
    sqs = FakeSQS(fail_once={"1"})
    result = aws.plan_handler({"run_id": "run-x"}, sqs=sqs)
    assert result["units"] == 4
    assert result["queued"] == {"https://sqs/ats": 1, "https://sqs/board": 2, "https://sqs/web": 1}
    assert {body["source"] for url, body in sqs.sent if url.endswith("board")} == {
        "linkedin",
        "naukri",
    }
    assert all(body["run_id"] == "run-x" for _, body in sqs.sent)


def test_plan_can_be_narrowed_to_sources(env):
    result = aws.plan_handler({"sources": ["greenhouse"]}, sqs=FakeSQS())
    assert result["units"] == 1


def test_missing_queue_is_a_config_error(env, monkeypatch):
    monkeypatch.delenv("TRAWL_QUEUE_WEB")
    with pytest.raises(Exception, match="no queue configured for the 'web' family"):
        aws.plan_handler({}, sqs=FakeSQS())


def test_send_batches_in_tens():
    sqs = FakeSQS()
    units = [WorkUnit.search("r", "linkedin", f"term {n}") for n in range(23)]
    assert queues.send(sqs, "q", units) == 23
    assert queues.route(units[:1], SourceRegistry.discover(), {"board": "q"}) == {"q": units[:1]}


class FakeWorker:
    def __init__(self, delivered):
        self.delivered = delivered

    async def run_units(self, units, deadline):
        class Run:
            def __init__(self, unit, ok):
                self.unit, self.delivered, self.status = (
                    unit,
                    ok,
                    "SUCCESS" if ok else "UNDELIVERED",
                )

        return [Run(u, self.delivered(u)) for u in units]


class Context:
    def get_remaining_time_in_millis(self):
        return 600_000


def test_work_reports_only_undelivered_and_malformed(monkeypatch):
    good = WorkUnit.search("r", "linkedin", "ok")
    lost = WorkUnit.search("r", "linkedin", "lost")
    monkeypatch.setattr(aws, "_worker", lambda: FakeWorker(lambda u: u != lost))
    event = {
        "Records": [
            {"messageId": "m1", "body": good.to_message()},
            {"messageId": "m2", "body": lost.to_message()},
            {"messageId": "m3", "body": "{not json"},
        ]
    }
    assert aws.work_handler(event, Context()) == {
        "batchItemFailures": [{"itemIdentifier": "m3"}, {"itemIdentifier": "m2"}]
    }


def test_source_secrets_are_cached_and_validated(monkeypatch):
    calls = []

    class Client:
        def get_secret_value(self, SecretId):
            calls.append(SecretId)
            return {"SecretString": json.dumps({"naukri": {"headers": {"appid": "200"}}})}

    secrets._cache.clear()
    assert secrets.source_secrets("arn:1", client=Client())["naukri"]["headers"]["appid"] == "200"
    secrets.source_secrets("arn:1", client=Client())
    assert calls == ["arn:1"]

    class Bad:
        def get_secret_value(self, SecretId):
            return {"SecretString": "[1, 2]"}

    with pytest.raises(ValueError, match="JSON object"):
        secrets.source_secrets("arn:2", client=Bad())
    assert secrets.source_secrets(None) == {}
