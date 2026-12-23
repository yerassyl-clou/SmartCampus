from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from app.services.assistant.personal_launch_fence_trial import LaunchFence


class Clock:
    mono = 20_000_000_000
    wall = datetime(2026, 12, 23, 6, 30, tzinfo=timezone.utc)

    def fixture(self):
        return LaunchFence(monotonic=lambda: self.mono, wall_clock=lambda: self.wall)


@pytest.mark.parametrize("outcome", ("already_marked", "assistant_daily_limit", "uncertain", None, "ok"))
def test_non_newly_marked_does_not_arm(outcome):
    c = Clock()
    f = c.fixture()
    assert not f.after_commit(outcome, c.wall + timedelta(seconds=5))
    assert not f.take_for_transport()


def test_absent_commit_ack_does_not_arm():
    assert not Clock().fixture().take_for_transport()


def test_same_grant_only_one_transport_after_commit():
    c = Clock()
    f = c.fixture()
    assert f.after_commit("newly_marked", c.wall + timedelta(seconds=5))
    with ThreadPoolExecutor(max_workers=10) as pool:
        assert sum(pool.map(lambda _: f.take_for_transport(), range(18))) == 1


@pytest.mark.parametrize("phase", ("commit", "transport"))
def test_monotonic_expiry_is_measured_before_begin_not_after_commit(phase):
    c = Clock()
    f = c.fixture()
    if phase == "commit":
        c.mono += 5_000_000_000
        assert not f.after_commit("newly_marked", c.wall + timedelta(seconds=6))
    else:
        assert f.after_commit("newly_marked", c.wall + timedelta(seconds=6))
        c.mono += 5_000_000_000
    assert not f.take_for_transport()


def test_absolute_db_expiry_also_prevents_send_after_suspend_or_lag():
    c = Clock()
    f = c.fixture()
    assert f.after_commit("newly_marked", c.wall + timedelta(seconds=2))
    c.wall += timedelta(seconds=2)
    assert not f.take_for_transport()


@pytest.mark.parametrize("deadline", (None, "2026", datetime(2026, 12, 23)))
def test_malformed_deadline_fails_closed(deadline):
    assert not Clock().fixture().after_commit("newly_marked", deadline)
