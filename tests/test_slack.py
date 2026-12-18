import json
from pathlib import Path

import pytest
import requests
from helpers import NOW

import hpc_gantt
from hpc_gantt import SlackError, SlackTarget, slack_comment, slack_post

TARGET = SlackTarget("xoxb-SECRET", "C0TEST")
API = "https://slack.com/api/"
UPLOAD_URL = "https://files.slack.com/upload/v1/SECRETPATH"
AUTH = {"Authorization": "Bearer xoxb-SECRET"}


class FakeResponse:
    """The parts of a requests.Response that slack_post reads."""

    def __init__(self, status_code: int = 200, payload: object = None):
        self.status_code, self.payload = status_code, payload

    def json(self):
        if self.payload is None:
            raise ValueError("not JSON")
        return self.payload


GOT_URL = FakeResponse(
    payload={"ok": True, "upload_url": UPLOAD_URL, "file_id": "F123"}
)
SENT = FakeResponse()
DONE = FakeResponse(payload={"ok": True, "files": [{"id": "F123"}]})


def refused(error: object):
    return FakeResponse(payload={"ok": False, "error": error})


def fake_post(monkeypatch: pytest.MonkeyPatch, *outcomes: object):
    """Make requests.post return or raise the given outcomes in turn; return the list of (url, kwargs) calls."""
    calls, queue = [], list(outcomes)

    def post(url: str, **kwargs: object):
        calls.append((url, kwargs))
        outcome = queue.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(hpc_gantt.requests, "post", post)
    return calls


@pytest.fixture
def png(tmp_path: Path):
    path = tmp_path / "chart.png"
    path.write_bytes(b"\x89PNG fake")
    return path


def test_post_makes_slacks_three_calls(monkeypatch: pytest.MonkeyPatch, png: Path):
    calls = fake_post(monkeypatch, GOT_URL, SENT, DONE)
    slack_post(png, TARGET, "hello")
    done = calls[2][1]["data"]
    assert calls[:2] == [
        (
            API + "files.getUploadURLExternal",
            {
                "headers": AUTH,
                "data": {
                    "filename": "chart.png",
                    "length": 9,
                    "alt_txt": "Gantt chart of the HPC usage plan",
                },
                "timeout": 30,
            },
        ),
        # No Authorization header: the bot token never goes to the upload address
        (
            UPLOAD_URL,
            {
                "data": b"\x89PNG fake",
                "headers": {"Content-Type": "application/octet-stream"},
                "timeout": 60,
            },
        ),
    ]
    assert calls[2] == (
        API + "files.completeUploadExternal",
        {"headers": AUTH, "data": done, "timeout": 30},
    )
    assert json.loads(done.pop("files")) == [{"id": "F123", "title": "HPC usage plan"}]
    assert done == {"channel_id": "C0TEST", "initial_comment": "hello"}


@pytest.mark.parametrize(
    "outcomes, failure",
    [
        (
            [requests.ConnectionError(f"refused: {UPLOAD_URL}")],
            "files.getUploadURLExternal: ConnectionError",
        ),
        ([FakeResponse(429)], "files.getUploadURLExternal: HTTP 429"),
        ([FakeResponse(200)], "files.getUploadURLExternal: unreadable reply"),
        (
            [FakeResponse(payload=["ok"])],
            "files.getUploadURLExternal: unreadable reply",
        ),
        (
            [FakeResponse(payload={"ok": True})],
            "files.getUploadURLExternal: unreadable reply",
        ),
        ([refused("invalid_auth")], "files.getUploadURLExternal: invalid_auth"),
        (
            [refused("Bad token xoxb-SECRET")],
            "files.getUploadURLExternal: no reason given",
        ),
        ([refused(None)], "files.getUploadURLExternal: no reason given"),
        ([GOT_URL, requests.Timeout(UPLOAD_URL)], "the file upload: Timeout"),
        ([GOT_URL, FakeResponse(500)], "the file upload: HTTP 500"),
        ([GOT_URL, SENT, FakeResponse(503)], "files.completeUploadExternal: HTTP 503"),
        (
            [GOT_URL, SENT, refused("not_in_channel")],
            "files.completeUploadExternal: not_in_channel",
        ),
    ],
)
def test_a_failure_stops_the_post_and_names_only_the_step_and_reason(
    monkeypatch: pytest.MonkeyPatch, png: Path, outcomes: list[object], failure: str
):
    # Run logs are public: no token, upload address or reply text. Nothing is tried twice, so nothing is posted twice.
    calls = fake_post(monkeypatch, *outcomes)
    with pytest.raises(SlackError) as raised:
        slack_post(png, TARGET, "hello")
    assert str(raised.value) == f"Posting to Slack failed at {failure}"
    assert len(calls) == len(outcomes)


def test_comment_gives_the_date_and_links_the_sheet():
    assert slack_comment("abc", NOW) == (
        "HPC usage plan, updated Tue 20 Oct. Add or change your runs in "
        "<https://docs.google.com/spreadsheets/d/abc/edit|the planning sheet>."
    )


def test_the_token_stays_out_of_the_targets_repr():
    assert "xoxb" not in repr(TARGET)


def test_comment_ends_with_a_tag_for_each_person():
    tagged = slack_comment("abc", NOW, ("U012AB3CD", "W9ZZZ"))
    assert tagged == slack_comment("abc", NOW) + " cc <@U012AB3CD> <@W9ZZZ>"


def test_the_people_tagged_stay_out_of_the_targets_repr():
    assert "U012AB3CD" not in repr(SlackTarget("xoxb-SECRET", "C0TEST", ("U012AB3CD",)))
