"""The check of what a case's text says: every statement that is not true is found."""

import pytest

from tests.histories import claims

NOW = "2026-10-09T15:00:00Z"  # A Friday.
CHECKS = ("disk", "dropped traffic", "version", "certificate", "link")


def line(time, message):
    return {"time": time, "level": "INFO", "message": message}


def file(name, entropy=7.99, complete=True, alert=False):
    about = {"name": name, "entropy": entropy, "complete": complete, "alert": alert}
    return {"id": "file-0001", **about}


def sensor(logs=(), files=(), failed=()):
    checks = [{"name": n, "result": "failed" if n in failed else "ok"} for n in CHECKS]
    return {
        "time": NOW,
        "logs": list(logs),
        "files": [{"path": "debug/a.log"}, *files],
        "version": {"shown": "1.0.0"},
        "health": {"checks": checks},
    }


def wrong(said, seen, changes=()):
    case = {"claims": said, "history": {"changes": list(changes)}, "fault": {}}
    return list(claims.wrong_claims(case, seen, lambda _: 7.99))


def test_a_text_without_statements_is_never_wrong():
    assert wrong({}, sensor()) == []


@pytest.mark.parametrize(
    ("seen", "status"),
    [
        (sensor(), "healthy"),
        (sensor(failed=["disk"]), "degraded"),
        (
            sensor([line("2026-10-09T12:00:00Z", "report not sent: no link")]),
            "offline",
        ),
        # It may be back in a moment, so the console does not say it yet.
        (
            sensor([line("2026-10-09T14:59:30Z", "report not sent: no link")]),
            "healthy",
        ),
        (
            sensor(
                [
                    line("2026-10-09T12:00:00Z", "report not sent: no link"),
                    line("2026-10-09T13:00:00Z", "reports are sent again"),
                ]
            ),
            "healthy",
        ),
    ],
)
def test_the_status_is_the_one_that_the_console_shows(seen, status):
    for said in ("healthy", "degraded", "offline"):
        assert bool(wrong({"status": said}, seen)) == (said != status)


def test_the_version_is_the_one_that_the_console_shows():
    assert wrong({"version": "1.0.0"}, sensor()) == []
    assert len(wrong({"version": "1.1.0"}, sensor())) == 1


@pytest.mark.parametrize(
    ("files", "true"),
    [
        ([], {"absent"}),
        ([file("other.txt")], {"absent"}),
        ([file("a.enc", complete=False, entropy=None)], {"incomplete"}),
        ([file("a.enc", alert=True)], {"complete", "alert", "right"}),
        ([file("a.enc", entropy=6.5)], {"complete", "no alert", "too low"}),
    ],
)
def test_each_statement_about_a_file_is_checked(files, true):
    words = ("absent", "complete", "incomplete", "alert", "no alert", "too low")
    for word in (*words, "right"):
        found = wrong({"files": {"a.enc": [word]}}, sensor(files=files))
        assert bool(found) == (word not in true), word


@pytest.mark.parametrize(
    ("words", "right", "others"),
    [
        ("today", "2026-10-09T00:10:00Z", ["2026-10-08T23:50:00Z"]),
        ("this morning", "2026-10-09T08:00:00Z", ["2026-10-09T13:00:00Z"]),
        ("this afternoon", "2026-10-09T13:00:00Z", ["2026-10-09T08:00:00Z"]),
        ("yesterday", "2026-10-08T09:00:00Z", ["2026-10-07T09:00:00Z", NOW]),
        ("yesterday afternoon", "2026-10-08T13:00:00Z", ["2026-10-08T09:00:00Z"]),
        ("last night", "2026-10-08T23:00:00Z", ["2026-10-08T13:00:00Z"]),
        ("On Wednesday", "2026-10-07T09:00:00Z", ["2026-09-30T09:00:00Z"]),
        ("on Friday", "2026-10-02T09:00:00Z", ["2026-10-09T09:00:00Z"]),
        ("this week", "2026-10-05T01:00:00Z", ["2026-10-04T23:00:00Z"]),
        ("two days ago", "2026-10-07T09:00:00Z", ["2026-10-06T09:00:00Z"]),
        ("for two days", "2026-10-06T20:00:00Z", ["2026-10-06T09:00:00Z"]),
        ("a week ago", "2026-10-02T09:00:00Z", ["2026-09-25T09:00:00Z"]),
    ],
)
def test_a_time_is_what_a_person_means_by_it(words, right, others):
    assert claims.times_in(f"It was {words}.") == [words]
    assert wrong({"times": {words: "it came"}}, sensor([line(right, "it came")])) == []
    for other in others:
        seen = sensor([line(other, "it came")])
        assert len(wrong({"times": {words: "it came"}}, seen)) == 1, other


def test_since_means_the_first_time():
    """A thing that began last week has not been so since yesterday."""
    seen = sensor(
        [line(f"2026-10-0{day}T09:00:00Z", "missed a file") for day in (1, 8)]
    )
    assert wrong({"times": {"yesterday": "missed"}}, seen) == []
    assert len(wrong({"times": {"since yesterday": "missed"}}, seen)) == 1


def test_a_thing_that_never_was_or_is_still_to_come_has_no_time():
    assert "never" in wrong({"times": {"today": "it came"}}, sensor())[0]
    later = sensor([line("2026-10-09T16:00:00Z", "it came")])
    assert len(wrong({"times": {"today": "it came"}}, later)) == 1


def test_a_time_can_be_that_of_a_file_or_of_much_traffic():
    changes = [
        {"time": "2026-10-08T09:00:00Z", "file": {"name": "a.enc"}},
        {"time": "2026-10-07T09:00:00Z", "rates": {}, "files": [{"name": "b.txt"}]},
    ]
    true = {"yesterday": "a.enc", "on Wednesday": "b.txt"}
    assert wrong({"times": true}, sensor(), changes) == []
    assert (
        wrong({"times": {"since Wednesday": "much traffic"}}, sensor(), changes) == []
    )
    assert len(wrong({"times": {"today": "a.enc"}}, sensor(), changes)) == 1


def test_an_asked_for_version_is_not_a_length_of_time():
    assert claims.times_in("It was asked for yesterday.") == ["yesterday"]
    assert claims.times_in("It was asked for on Tuesday.") == ["on Tuesday"]
    assert claims.OTHER_TIMES.search("It began at noon")
