from datetime import date
from pathlib import Path

import pytest
from helpers import EXAMPLE_TABS, NOW, make_xlsx, png_size, with_runs

import hpc_gantt
from hpc_gantt import (
    DESTINATION,
    SheetError,
    SlackError,
    SlackTarget,
    UploadError,
    slack_comment,
    update_chart,
)


@pytest.fixture
def uploads(monkeypatch: pytest.MonkeyPatch):
    """Serve the example sheet, and record the destination of each upload (checking it was a PNG)."""
    sent = []
    monkeypatch.setattr(
        hpc_gantt, "download_workbook", lambda sheet_id: make_xlsx(EXAMPLE_TABS)
    )

    def fake_upload(local: Path, destination: str):
        png_size(local)
        sent.append(destination)

    monkeypatch.setattr(hpc_gantt, "rclone_upload", fake_upload)
    return sent


def test_no_upload_writes_the_chart(uploads: list[str], tmp_path: Path):
    assert update_chart("ID", NOW.date(), NOW, None, tmp_path / "c.png") == 0
    assert png_size(tmp_path / "c.png")[0] == 1680 and uploads == []


def test_upload_sends_a_fresh_png(uploads: list[str]):
    assert update_chart("ID", NOW.date(), NOW, "dropbox:/test/x.png", None) == 0
    assert uploads == ["dropbox:/test/x.png"]


def test_unreadable_sheet_uploads_nothing(
    uploads: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    def broken(sheet_id: str):
        raise SheetError("download failed with HTTP 404")

    monkeypatch.setattr(hpc_gantt, "download_workbook", broken)
    assert update_chart("ID", NOW.date(), NOW, DESTINATION, None) == 1
    assert uploads == [] and "HTTP 404" in capsys.readouterr().err


def test_upload_failure_exits_1(
    uploads: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    def failing(local: Path, destination: str):
        raise UploadError("rclone isn't installed (or isn't on PATH)")

    monkeypatch.setattr(hpc_gantt, "rclone_upload", failing)
    assert update_chart("ID", NOW.date(), NOW, DESTINATION, None) == 1
    assert "rclone isn't installed" in capsys.readouterr().err


@pytest.mark.parametrize(
    "problem_rows, logged",
    [
        (0, ""),
        (1, "The sheet has 1 problem, listed at the bottom of the chart.\n"),
        (2, "The sheet has 2 problems, listed at the bottom of the chart.\n"),
    ],
)
def test_only_the_number_of_sheet_problems_is_logged(
    uploads: list[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    problem_rows: int,
    logged: str,
):
    # Run logs are public on GitHub, so names and sheet text stay out of them
    good = ["Alex", "x", "Mahuika", date(2026, 10, 19), date(2026, 10, 23)]
    bad = [
        ["Jamie", "x", "Mahuika", date(2026, 10, 19), date(2026, 10, 23)],
        ["Casey", "x", "Frontera", "early Nov", date(2026, 11, 13)],
    ]
    tabs = with_runs(good, *bad[:problem_rows])
    monkeypatch.setattr(
        hpc_gantt, "download_workbook", lambda sheet_id: make_xlsx(tabs)
    )
    assert update_chart("ID", NOW.date(), NOW, None, tmp_path / "c.png") == 0
    assert capsys.readouterr().err == logged


def test_cli_flags(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    # Without --post-to-slack nothing is posted, even when the Slack settings are there
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-1")
    monkeypatch.setenv("SLACK_CHANNEL_ID", "C0TEST")
    seen = []
    monkeypatch.setattr(
        hpc_gantt,
        "update_chart",
        lambda sheet_id, today, now, upload_to, output, slack: (
            seen.append((sheet_id, today, upload_to, output, slack)) or 0
        ),
    )
    monkeypatch.setenv("SHEET_ID", "abc")
    with pytest.raises(SystemExit) as no_upload:
        hpc_gantt.app(
            [
                "--no-upload",
                "--output",
                str(tmp_path / "c.png"),
                "--pretend-today-is",
                "2026-10-20",
            ]
        )
    with pytest.raises(SystemExit) as default:
        hpc_gantt.app([])
    assert (no_upload.value.code, default.value.code) == (0, 0)
    assert seen[0] == ("abc", date(2026, 10, 20), None, tmp_path / "c.png", None)
    assert seen[1][2:] == (DESTINATION, None, None)


def test_missing_sheet_id(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("SHEET_ID", raising=False)
    with pytest.raises(SystemExit) as exit_info:
        hpc_gantt.app(["--no-upload"])
    assert exit_info.value.code == 1


SLACK = SlackTarget("xoxb-SECRET", "C0TEST")
# The example sheet has one row that can't be drawn, so every run logs this first
ONE_PROBLEM = "The sheet has 1 problem, listed at the bottom of the chart.\n"


@pytest.fixture
def posts(monkeypatch: pytest.MonkeyPatch):
    """Record the target and comment of each Slack post (checking the file was a PNG)."""
    sent = []

    def fake_post(png: Path, target: SlackTarget, comment: str):
        png_size(png)
        sent.append((target, comment))

    monkeypatch.setattr(hpc_gantt, "slack_post", fake_post)
    return sent


def test_chart_goes_to_dropbox_and_slack(
    uploads: list[str], posts: list[tuple], capsys: pytest.CaptureFixture[str]
):
    assert update_chart("ID", NOW.date(), NOW, "dropbox:/test/x.png", None, SLACK) == 0
    assert uploads == ["dropbox:/test/x.png"]
    assert posts == [(SLACK, slack_comment("ID", NOW))]
    assert (
        capsys.readouterr().out
        == "Uploaded to dropbox:/test/x.png\nPosted the chart to Slack\n"
    )


def test_slack_alone(uploads: list[str], posts: list[tuple], tmp_path: Path):
    assert update_chart("ID", NOW.date(), NOW, None, tmp_path / "c.png", SLACK) == 0
    assert uploads == [] and len(posts) == 1 and png_size(tmp_path / "c.png")[0] == 1680


def test_unreadable_sheet_posts_nothing(
    uploads: list[str], posts: list[tuple], monkeypatch: pytest.MonkeyPatch
):
    def broken(sheet_id: str):
        raise SheetError("download failed with HTTP 404")

    monkeypatch.setattr(hpc_gantt, "download_workbook", broken)
    assert update_chart("ID", NOW.date(), NOW, DESTINATION, None, SLACK) == 1
    assert uploads == [] and posts == []


def test_dropbox_failure_still_posts_and_exits_1(
    uploads: list[str],
    posts: list[tuple],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    def failing(local: Path, destination: str):
        raise UploadError("rclone failed: exit code 1")

    monkeypatch.setattr(hpc_gantt, "rclone_upload", failing)
    assert update_chart("ID", NOW.date(), NOW, DESTINATION, None, SLACK) == 1
    assert len(posts) == 1
    assert capsys.readouterr().err == ONE_PROBLEM + "rclone failed: exit code 1\n"


def test_slack_failure_still_uploads_and_exits_1(
    uploads: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    def failing(png: Path, target: SlackTarget, comment: str):
        raise SlackError(
            "Posting to Slack failed at files.completeUploadExternal: not_in_channel"
        )

    monkeypatch.setattr(hpc_gantt, "slack_post", failing)
    assert update_chart("ID", NOW.date(), NOW, DESTINATION, None, SLACK) == 1
    assert uploads == [DESTINATION]
    assert capsys.readouterr().err == (
        ONE_PROBLEM
        + "Posting to Slack failed at files.completeUploadExternal: not_in_channel\n"
    )


@pytest.fixture
def seen(monkeypatch: pytest.MonkeyPatch):
    """Replace update_chart, recording the Slack target of each call."""
    targets = []
    monkeypatch.setattr(
        hpc_gantt,
        "update_chart",
        lambda sheet_id, today, now, upload_to, output, slack: (
            targets.append(slack) or 0
        ),
    )
    monkeypatch.setenv("SHEET_ID", "abc")
    monkeypatch.delenv("SLACK_MENTION_IDS", raising=False)
    return targets


def test_post_to_slack_reads_and_strips_its_settings(
    seen: list, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("SLACK_BOT_TOKEN", " xoxb-1\n")
    monkeypatch.setenv("SLACK_CHANNEL_ID", "C0TEST\n")
    with pytest.raises(SystemExit) as exit_info:
        hpc_gantt.app(["--post-to-slack"])
    assert exit_info.value.code == 0 and seen == [SlackTarget("xoxb-1", "C0TEST")]


@pytest.mark.parametrize(
    "token, channel, missing",
    [
        (None, "C0TEST", "SLACK_BOT_TOKEN"),
        (" ", "C0TEST", "SLACK_BOT_TOKEN"),
        ("xoxb-1", "", "SLACK_CHANNEL_ID"),
    ],
)
def test_post_to_slack_stops_early_without_its_settings(
    seen: list,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    token: str | None,
    channel: str,
    missing: str,
):
    monkeypatch.delenv("SLACK_BOT_TOKEN", raising=False)
    if token is not None:
        monkeypatch.setenv("SLACK_BOT_TOKEN", token)
    monkeypatch.setenv("SLACK_CHANNEL_ID", channel)
    with pytest.raises(SystemExit) as exit_info:
        hpc_gantt.app(["--post-to-slack"])
    assert exit_info.value.code == 1 and seen == []
    assert capsys.readouterr().err == f"{missing} isn't set\n"


@pytest.mark.parametrize("name", ["SLACK_BOT_TOKEN", "SLACK_CHANNEL_ID"])
def test_post_to_slack_stops_early_on_a_mangled_setting(
    seen: list,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    name: str,
):
    # A curly quote picked up when pasting would crash inside http.client, putting a traceback in the public log
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-1")
    monkeypatch.setenv("SLACK_CHANNEL_ID", "C0TEST")
    monkeypatch.setenv(name, "SECRET\u201d")
    with pytest.raises(SystemExit) as exit_info:
        hpc_gantt.app(["--post-to-slack"])
    assert exit_info.value.code == 1 and seen == []
    assert capsys.readouterr().err == f"{name} has a non-ASCII character in it\n"


def test_slack_post_tags_the_people_named(uploads: list[str], posts: list[tuple]):
    target = SlackTarget("xoxb-SECRET", "C0TEST", ("U012AB3CD",))
    assert update_chart("ID", NOW.date(), NOW, None, None, target) == 0
    assert posts == [(target, slack_comment("ID", NOW) + " cc <@U012AB3CD>")]


@pytest.mark.parametrize(
    "setting, mentions",
    [
        (" U012AB3CD, W9ZZZ\n", ("U012AB3CD", "W9ZZZ")),
        ("U012AB3CD W9ZZZ", ("U012AB3CD", "W9ZZZ")),
        ("", ()),
        (" \n", ()),
    ],
)
def test_post_to_slack_reads_who_to_tag(
    seen: list, monkeypatch: pytest.MonkeyPatch, setting: str, mentions: tuple[str, ...]
):
    # On GitHub a secret that isn't set arrives as an empty string: nobody is tagged
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-1")
    monkeypatch.setenv("SLACK_CHANNEL_ID", "C0TEST")
    monkeypatch.setenv("SLACK_MENTION_IDS", setting)
    with pytest.raises(SystemExit) as exit_info:
        hpc_gantt.app(["--post-to-slack"])
    assert exit_info.value.code == 0
    assert seen == [SlackTarget("xoxb-1", "C0TEST", mentions)]


@pytest.mark.parametrize(
    "setting",
    [
        "@Alex",
        "U012AB3CD>",
        "u012ab3cd",
        "U012ab3cd",
        "U012AB3CD;W1",
        "U012AB3CD,,\u00e9",
        "U1|x",
        "<!channel>",
    ],
)
def test_post_to_slack_stops_early_on_something_that_isnt_a_member_id(
    seen: list,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    setting: str,
):
    # The message never repeats the setting: run logs are public
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-1")
    monkeypatch.setenv("SLACK_CHANNEL_ID", "C0TEST")
    monkeypatch.setenv("SLACK_MENTION_IDS", setting)
    with pytest.raises(SystemExit) as exit_info:
        hpc_gantt.app(["--post-to-slack"])
    assert exit_info.value.code == 1 and seen == []
    assert (
        capsys.readouterr().err
        == "SLACK_MENTION_IDS must hold Slack member IDs, like U012AB3CD\n"
    )


def test_no_post_to_slack_posts_nothing(seen: list, monkeypatch: pytest.MonkeyPatch):
    # The workflow passes this option on every run started by hand without the box ticked
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-1")
    monkeypatch.setenv("SLACK_CHANNEL_ID", "C0TEST")
    with pytest.raises(SystemExit) as exit_info:
        hpc_gantt.app(["--no-post-to-slack"])
    assert exit_info.value.code == 0 and seen == [None]


def test_a_run_that_doesnt_post_ignores_who_to_tag(
    seen: list, monkeypatch: pytest.MonkeyPatch
):
    # Only a run that posts reads the setting, so a mistake in it can't stop a plain refresh of the chart
    monkeypatch.setenv("SLACK_MENTION_IDS", "@Alex")
    with pytest.raises(SystemExit) as exit_info:
        hpc_gantt.app(["--no-post-to-slack"])
    assert exit_info.value.code == 0 and seen == [None]
