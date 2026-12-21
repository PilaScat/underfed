from __future__ import annotations

import gzip
from collections import Counter
from pathlib import Path

import pytest
from conftest import corrupt_loop, healthy, holed, starving, storm, ticks

from underfed.detector import Thresholds
from underfed.replay import run

QUICK = Thresholds(ratio=0.70, confirm_seconds=45, warmup_seconds=60, stable_seconds=180)
EIGHT_SEPTEMBER = Path(__file__).parent / "fixtures" / "delaybuf-2026-09-07-08.log.gz"
FOURTEEN_SEPTEMBER = Path(__file__).parent / "fixtures" / "delaybuf-2026-09-14.log.gz"
STARVED_FEEDS = {"202096.ts", "94281.ts", "202121.ts", "202099.ts", "542034.ts"}
STARVED_AT_1757 = "272355.ts"


@pytest.mark.parametrize(
    ("stable_seconds", "triggers", "feeds"),
    [(0, 49, STARVED_FEEDS), (180, 83, STARVED_FEEDS | {STARVED_AT_1757})],
)
def test_the_evening_of_8_september_triggers_only_on_the_starved_feeds(
    tmp_path: Path, stable_seconds: int, triggers: int, feeds: set[str]
):
    log = tmp_path / "delaybuf.log"
    log.write_bytes(gzip.decompress(EIGHT_SEPTEMBER.read_bytes()))
    thresholds = Thresholds(
        ratio=0.70, confirm_seconds=45, warmup_seconds=60, stable_seconds=stable_seconds
    )
    outcome = run(log, thresholds)
    per_feed = Counter(hit.feed for hit in outcome.hits)
    assert len(outcome.feeds) == 26
    assert set(per_feed) == feeds
    assert sum(per_feed.values()) == triggers


def test_the_feed_caught_at_17_57_was_feeding_the_player_below_half_the_content_rate(
    tmp_path: Path,
):
    log = tmp_path / "delaybuf.log"
    log.write_bytes(gzip.decompress(EIGHT_SEPTEMBER.read_bytes()))
    hits = [hit for hit in run(log, Thresholds()).hits if hit.feed == STARVED_AT_1757]
    assert len(hits) == 1
    assert hits[0].percent < 60
    lines = [
        line for line in log.read_text().splitlines()
        if f"[{STARVED_AT_1757}]" in line and "cushion=0s" in line
    ]
    assert len(lines) >= 4


def test_the_feeds_starved_from_the_tune_are_caught_on_their_second_line(tmp_path: Path):
    log = tmp_path / "delaybuf.log"
    log.write_bytes(gzip.decompress(EIGHT_SEPTEMBER.read_bytes()))
    early = [hit for hit in run(log, Thresholds()).hits if hit.seconds <= 16]
    assert [(hit.feed, hit.when(0), hit.percent) for hit in early] == [
        ("202096.ts", "07 Sep 09:48:49", 56),
        ("542034.ts", "08 Sep 19:07:37", 37),
        ("542034.ts", "08 Sep 19:11:56", 37),
        ("94281.ts", "08 Sep 20:23:19", 32),
    ]


def fourteen_september(tmp_path: Path) -> Path:
    log = tmp_path / "delaybuf.log"
    log.write_bytes(gzip.decompress(FOURTEEN_SEPTEMBER.read_bytes()))
    return log


def test_the_evening_of_14_september_triggers_on_timestamps_only_on_the_broken_feed(
    tmp_path: Path,
):
    outcome = run(fourteen_september(tmp_path), Thresholds())
    assert outcome.hits == []
    assert {found.feed for found in outcome.storms} == {"542059.ts"}
    assert len(outcome.storms) == 47
    first = outcome.storms[0]
    assert first.when(0) == "14 Sep 17:35:40"
    assert first.seconds == 15


def test_the_same_evening_with_the_rule_off_switches_nothing(tmp_path: Path):
    outcome = run(fourteen_september(tmp_path), Thresholds(storm_per_minute=0))
    assert outcome.hits == []
    assert outcome.storms == []


def test_a_storm_is_named_in_the_summary(tmp_path: Path):
    outcome = run(write(tmp_path, ticks(0, 5, healthy) + storm(0, 20)), QUICK)
    assert len(outcome.storms) == 1
    assert "542059.ts" in outcome.summary()
    assert "timestamp discontinuities" in outcome.summary()


def test_corrupt_packet_loops_are_named_in_the_summary(tmp_path: Path):
    lines = ticks(0, 5, healthy) + [corrupt_loop(second) for second in (0, 105, 160)]
    outcome = run(write(tmp_path, lines), QUICK)
    assert len(outcome.loops) == 1
    assert "198329.ts" in outcome.summary()
    assert "corrupt-packet loops" in outcome.summary()


def write(tmp_path: Path, lines: list[str]) -> Path:
    path = tmp_path / "delaybuf.log"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_a_quiet_log_reports_no_triggers(tmp_path: Path):
    outcome = run(write(tmp_path, ticks(0, 40, healthy)), QUICK)
    assert outcome.hits == []
    assert outcome.samples == 40
    assert "nothing would have been switched" in outcome.summary()


def test_a_starving_source_is_named_in_the_summary(tmp_path: Path):
    lines = ticks(0, 5, healthy) + ticks(5, 6, starving)
    outcome = run(write(tmp_path, lines), QUICK)
    assert [hit.feed for hit in outcome.hits] == ["202121.ts"]
    assert "202121.ts" in outcome.summary()
    assert "23%" in outcome.summary()


def test_noise_between_telemetry_lines_is_skipped(tmp_path: Path):
    lines = ticks(0, 5, healthy) + ["upstream EOF", "upstream connected edge=x.lol"]
    lines += ticks(5, 6, starving)
    outcome = run(write(tmp_path, lines), QUICK)
    assert outcome.lines == len(lines)
    assert outcome.samples == 11
    assert len(outcome.hits) == 1


def test_a_log_without_telemetry_says_so(tmp_path: Path):
    outcome = run(write(tmp_path, ["nothing", "useful"]), QUICK)
    assert outcome.samples == 0
    assert "No telemetry" in outcome.summary()


def test_a_missing_file_is_reported_not_swallowed(tmp_path: Path):
    try:
        run(tmp_path / "absent.log", QUICK)
    except FileNotFoundError as error:
        assert "absent.log" in str(error)
    else:
        raise AssertionError("a missing log should raise")


def test_a_stricter_threshold_finds_more(tmp_path: Path):
    lines = ticks(0, 5, healthy) + [
        starving(tick).replace("in=1.00Mbps", "in=3.40Mbps") for tick in range(5, 12)
    ]
    path = write(tmp_path, lines)
    lenient = run(path, QUICK)
    strict = run(path, Thresholds(ratio=0.90, confirm_seconds=45, warmup_seconds=60))
    assert lenient.hits == []
    assert strict.hits != []


def test_missing_video_is_named_in_the_summary(tmp_path: Path):
    outcome = run(write(tmp_path, ticks(0, 6, holed)), QUICK)
    assert len(outcome.holes) == 1
    assert "542062.ts" in outcome.summary()
    assert "missing 50% of its picture and sound" in outcome.summary()
