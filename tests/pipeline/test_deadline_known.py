from strata.contracts.jobs import JobPostingV1
from strata.sdk import KeyIndex
from strata.storage.local import LocalStorage

from trawl.pipeline.deadline import Deadline
from trawl.pipeline.known import KnownKeys


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


def test_deadline():
    clock = Clock()
    deadline = Deadline.after(10, clock=clock)
    assert deadline.remaining == 10
    clock.now += 6
    assert deadline.share(0.5).remaining == 2
    clock.now += 5
    assert deadline.expired
    assert not Deadline.never().expired
    assert Deadline.never().share(0.1).remaining == float("inf")


def test_lambda_deadline_keeps_a_reserve():
    assert 0 < Deadline.from_lambda(900_000, reserve_seconds=45).remaining <= 855
    assert Deadline.from_lambda(10_000).expired


def test_known_keys_combine_index_and_session(tmp_path):
    storage = LocalStorage(tmp_path)
    storage.put(KeyIndex.object_key(JobPostingV1), KeyIndex.from_keys(["a" * 64]).dumps())
    known = KnownKeys.load(storage)
    assert "a" * 64 in known
    assert "b" * 64 not in known
    known.add(["b" * 64])
    assert "b" * 64 in known
    assert len(known) == 2


def test_missing_index_means_nothing_is_known(tmp_path):
    assert len(KnownKeys.load(LocalStorage(tmp_path))) == 0
