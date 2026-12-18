# Posting the Chart to Slack Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The weekly run uploads the chart PNG to Slack as a file, so it shows as a picture in the channel, and still uploads it to Dropbox.

**Architecture:**
- **One new edge:** `slack_post` sends the PNG through Slack's three-step file upload with `requests`. It sits beside `rclone_upload` in `hpc_gantt.py` and is tested the same way, with a fake in place of the network.
- **Wiring:** `update_chart` takes an optional Slack target and tries Dropbox and Slack independently. `main` gets `--post-to-slack`, off by default.
- **Workflow:** scheduled runs pass the flag; a manual run passes it only when its tick box is ticked.

**Tech Stack:** Python 3.14, uv, requests, cyclopts, pytest, GitHub Actions, Slack Web API (`files.getUploadURLExternal`, `files.completeUploadExternal`).

**Spec:** [docs/superpowers/specs/2026-12-18-slack-chart-post-design.md](../specs/2026-12-18-slack-chart-post-design.md). Read it first.

## Global Constraints

- **No new dependency.** All code stays in `hpc_gantt.py`; Slack is called with `requests`.
- **Tests stay offline.** Fakes are monkeypatched onto `hpc_gantt.requests.post` and `hpc_gantt.slack_post`.
- **The run log is public.** Never print the bot token, the channel ID, the sheet ID, Slack's upload URL, the text of a Slack reply, or a `requests` exception's message (it carries the URL). A Slack failure names only the step and one of: the exception's type, the HTTP status, or Slack's error code.
- **No retries** of any Slack call, so a chart is never posted twice.
- **Exact copy:**
  - file title: `HPC usage plan`;
  - alt text: `Gantt chart of the HPC usage plan`;
  - message: `HPC usage plan, updated Mon 21 Dec. Add or change your runs in <SHEET_URL|the planning sheet>.`, where `SHEET_URL` is `https://docs.google.com/spreadsheets/d/<SHEET_ID>/edit`.
- **Settings:** `SLACK_BOT_TOKEN` and `SLACK_CHANNEL_ID`, read from the environment; on GitHub they are secrets in the existing `dropbox` environment.
- **Style, enforced by the shared CI:** numpydoc docstrings (Parameters, Returns, Raises) on everything in `hpc_gantt.py`, and a type on every function argument, in tests too (ruff `ANN001`).
- **Checks (`CHECKS`):** `uv run ruff check && uv run ruff format --check && uv run deptry . && uv run ty check && uvx npdlint check && uv run pytest -q`. Run `uv run ruff format` first. ruff also formats the Python blocks inside Markdown files, this plan and the README included, and the shared CI fails if any would change.
- **Git:** work on `feat/slack-chart-post`. Commit messages end with the `Co-Authored-By` line only. Never push without the user's go-ahead.

## Review Focus

1. **A secret saved with a trailing newline or spaces** (easy when pasting): the post still works, because both settings are stripped. Test in Task 2.
2. **Slack answers `ok: false` with something other than a plain error code, or with none:** the log says `no reason given` and never echoes the reply. Test in Task 1.
3. **A network error whose message carries the upload URL:** the log names only the exception's type. Test in Task 1.
4. **Slack is rate-limiting or down** (HTTP 429 or 5xx, with a body that isn't JSON): the post fails at that step with the status, and nothing is sent again. Test in Task 1.
5. **One of Dropbox and Slack fails:** the other still happens and the run exits 1. Tests in Task 2.

---

### Task 1: `slack_post`

**Files:**
- Modify: `hpc_gantt.py` (new "Slack" section between "upload" and "the command"; add `import json`, `import re`, and `field` to the dataclasses import)
- Create: `tests/test_slack.py`

**Interfaces:**
- Produces:
  - `class SlackError(Exception)`
  - `@dataclass(frozen=True) class SlackTarget` with `token: str = field(repr=False)` and `channel: str`
  - `slack_comment(sheet_id: str, updated: datetime) -> str`
  - `slack_post(png: Path, target: SlackTarget, comment: str) -> None`, which raises `SlackError`

- [ ] **Step 1: Write the failing tests** in `tests/test_slack.py`

```python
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
```

- [ ] **Step 2: Run them and see them fail**

Run: `uv run pytest tests/test_slack.py -q`
Expected: an import error, because `SlackError` doesn't exist yet.

- [ ] **Step 3: Implement the "Slack" section of `hpc_gantt.py`**

Signatures as in **Interfaces**. Decisions the tests don't spell out:
- **Form fields, not JSON:** both API calls send `data=` (form-encoded), because `files.getUploadURLExternal` doesn't take a JSON body. `files` is a JSON string inside the form.
- **Where the token goes:** only in the `Authorization: Bearer` header of the two `slack.com/api/` calls.
- **One private helper** for those two calls, e.g. `_slack_api(method: str, token: str, fields: Mapping[str, object]) -> dict[str, Any]`. It returns the reply only when it is a dict with a true `ok`.
- **Reasons, in this order:** a `requests.RequestException` gives its type's name; a status other than 200 gives `HTTP <status>`; a body that isn't JSON (`ValueError` from `.json()`), isn't a dict, or lacks `upload_url`/`file_id` gives `unreadable reply`; `ok` false gives Slack's `error` if it matches `[a-z0-9_]+` in full, otherwise `no reason given`.
- **The upload** succeeds on HTTP 200; its body is ignored.
- **The comment's date** is formatted like `chart_subtitle`'s: `f"{updated:%a} {updated.day} {updated:%b}"`.

- [ ] **Step 4: Run the tests and the checks**

Run: `uv run pytest tests/test_slack.py -q`, then `CHECKS`
Expected: all pass (63 existing tests plus the new ones).

- [ ] **Step 5: Commit**

```bash
git add hpc_gantt.py tests/test_slack.py
git commit -m "feat: post the chart to Slack as an uploaded file"
```

---

### Task 2: `--post-to-slack`

**Files:**
- Modify: `hpc_gantt.py` (`update_chart`, `main`, the `App` help text, the module docstring)
- Modify: `tests/test_cli.py`

**Interfaces:**
- Consumes: `SlackTarget`, `SlackError`, `slack_comment`, `slack_post` from Task 1.
- Produces:
  - `update_chart(sheet_id: str, today: date, now: datetime, upload_to: str | None, output: Path | None, slack: SlackTarget | None = None) -> int`
  - `main(*, upload: bool = True, post_to_slack: bool = False, output: Path | None = None, upload_to: str = DESTINATION, pretend_today_is: date | None = None) -> int`, which gives the options `--post-to-slack` and `--no-post-to-slack`

- [ ] **Step 1: Write the failing tests** in `tests/test_cli.py`

Add `SlackError`, `SlackTarget` and `slack_comment` to the `hpc_gantt` import, then:

```python
SLACK = SlackTarget("xoxb-SECRET", "C0TEST")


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
    assert len(posts) == 1 and capsys.readouterr().err == "rclone failed: exit code 1\n"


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
    assert (
        capsys.readouterr().err
        == "Posting to Slack failed at files.completeUploadExternal: not_in_channel\n"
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
```

Also change the existing `test_cli_flags`, so it proves that nothing is posted without the flag, even when the Slack settings are in the environment:
- at its top, set `SLACK_BOT_TOKEN` and `SLACK_CHANNEL_ID` with `monkeypatch.setenv`;
- its `update_chart` lambda takes a sixth parameter, `slack`, and appends `(sheet_id, today, upload_to, output, slack)`;
- its last two assertions become `seen[0] == ("abc", date(2026, 10, 20), None, tmp_path / "c.png", None)` and `seen[1][2:] == (DESTINATION, None, None)`.

- [ ] **Step 2: Run them and see them fail**

Run: `uv run pytest tests/test_cli.py -q`
Expected: the new tests fail (`update_chart` takes 5 arguments; no `--post-to-slack` option).

- [ ] **Step 3: Implement**

- **`update_chart`:** an unreadable sheet still returns 1 before anything is sent. With neither `upload_to` nor `slack`, it writes the chart and prints `Wrote <path>` as now. Otherwise it draws once (to `output`, or to a temporary file), then tries Dropbox if `upload_to` is set and Slack if `slack` is set, in that order. Each success prints its line (`Uploaded to <upload_to>`, `Posted the chart to Slack`); each failure prints its error to stderr. It returns 1 if either failed. The Slack comment is `slack_comment(sheet_id, now)`.
- **`main`:** with `--post-to-slack`, read `SLACK_BOT_TOKEN` then `SLACK_CHANNEL_ID`, stripped. If one is empty or unset, print `<NAME> isn't set` to stderr and return 1 without calling `update_chart`. Without the flag, pass `slack=None` and don't read them.
- **Words:** the module docstring and the `App` help become "…upload it to Dropbox and post it to Slack."; document the new parameters in both docstrings.

- [ ] **Step 4: Run the tests and the checks**

Run: `CHECKS`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add hpc_gantt.py tests/test_cli.py
git commit -m "feat: add --post-to-slack, tried independently of the Dropbox upload"
```

---

### Task 3: The workflow, the README and the docs

**Files:**
- Modify: `.github/workflows/update-chart.yml`
- Modify: `tests/test_workflows.py`
- Modify: `README.md`
- Modify: `pyproject.toml` (the `description`)
- Modify: `docs/superpowers/specs/2026-10-20-hpc-usage-gantt-design.md` (one pointer line)

**Interfaces:**
- Consumes: the `--post-to-slack` and `--no-post-to-slack` options, and the two environment variables, from Task 2.

- [ ] **Step 1: Write the failing test** in `tests/test_workflows.py`

```python
def test_only_scheduled_runs_post_to_slack_unasked():
    # A run started by hand refreshes Dropbox quietly unless its "Post to Slack" box is ticked
    text = (
        Path(__file__).parent.parent / ".github" / "workflows" / "update-chart.yml"
    ).read_text()
    assert (
        "${{ (github.event_name == 'schedule' || inputs.post_to_slack) && '--post-to-slack' || '--no-post-to-slack' }}"
        in text
    )
    assert (
        "post_to_slack:\n        description: Post the chart to Slack as well\n        type: boolean\n        default: false\n"
        in text
    )
```

Run: `uv run pytest tests/test_workflows.py -q`. Expected: this test fails.

- [ ] **Step 2: Change `.github/workflows/update-chart.yml`**

The triggers become:

```yaml
on:
  schedule:
    - cron: "53 8 * * 1"  # Mondays 08:53 in NZ, so the chart is in Slack by about 9am
      timezone: "Pacific/Auckland"
  workflow_dispatch:  # the "Run workflow" button
    inputs:
      post_to_slack:
        description: Post the chart to Slack as well
        type: boolean
        default: false
```

The last step of the `chart` job becomes:

```yaml
      - name: Draw the chart, upload it to Dropbox and post it to Slack
        # Scheduled runs always post. A run started by hand posts only if its box was ticked.
        run: uv run --locked --no-dev hpc_gantt.py ${{ (github.event_name == 'schedule' || inputs.post_to_slack) && '--post-to-slack' || '--no-post-to-slack' }}
        env:
          SHEET_ID: ${{ secrets.SHEET_ID }}
          SLACK_BOT_TOKEN: ${{ secrets.SLACK_BOT_TOKEN }}
          SLACK_CHANNEL_ID: ${{ secrets.SLACK_CHANNEL_ID }}
```

The two `RCLONE_CONFIG_DROPBOX_*` lines and their comment stay as they are, under these. Nothing else in the file changes.

**If GitHub rejects `timezone`** (found in the rollout, step 5): remove that line and use `cron: "53 20 * * 0"  # Sundays 20:53 UTC: Monday 09:53 NZDT, or 08:53 NZST`.

- [ ] **Step 3: Check the YAML parses and the test passes**

Run: `uv run --no-project --with pyyaml python -c "import yaml, sys; w = yaml.safe_load(open('.github/workflows/update-chart.yml')); print(w[True]['schedule'], list(w[True]['workflow_dispatch']['inputs']))"`
Expected: `[{'cron': '53 8 * * 1', 'timezone': 'Pacific/Auckland'}] ['post_to_slack']` (YAML reads the key `on` as `True`).
Then: `uv run pytest tests/test_workflows.py -q`. Expected: pass.

- [ ] **Step 4: Update `README.md`**

- **Opening:** it draws the chart, uploads it to Dropbox and posts it to the team's Slack channel. Replace the sentence about the Slack workflow posting the share link. Link both design docs.
- **"Try it on your laptop":** add the Slack trial. The token is typed at a hidden prompt, so it stays out of the shell history:

  ```bash
  read -s SLACK_BOT_TOKEN && export SLACK_BOT_TOKEN
  SHEET_ID=<id> SLACK_CHANNEL_ID=<a test channel's ID> uv run hpc_gantt.py --no-upload --post-to-slack
  ```

- **Replace "The share link and the Slack workflow" with "The Slack post":** what the message looks like (the chart as a picture, titled "HPC usage plan", under one line that links the sheet), then **"The Slack app"**, how to rebuild it:
  1. At <https://api.slack.com/apps>, choose "Create New App" → "From a manifest", pick the workspace and paste:

     ```yaml
     display_information:
       name: HPC Gantt Bot
       description: Posts the weekly HPC usage chart
     features:
       bot_user:
         display_name: HPC Gantt Bot
     oauth_config:
       scopes:
         bot:
           - files:write
     ```

  2. "Install to Workspace", then copy the "Bot User OAuth Token" (it starts with `xoxb-`) from "OAuth & Permissions".
  3. In the channel, run `/invite @HPC Gantt Bot`.
  4. The channel's ID is at the bottom of the channel's details ("About" tab); it starts with `C`.
  5. Set the two secrets (each command prompts for its value and hides it):

     ```bash
     gh secret set SLACK_BOT_TOKEN --env dropbox --repo ucgmsim/hpc_gantt_bot
     gh secret set SLACK_CHANNEL_ID --env dropbox --repo ucgmsim/hpc_gantt_bot
     ```

  Keep one sentence saying the chart is also at `dropbox:/QuakeCoRE/hpc_usage_gantt.png` and that `rclone link` makes a share link for it.
- **"How it runs":** Mondays at about 9am NZ time, through daylight saving. Scheduled runs post to Slack; a run started by hand posts only with "Post the chart to Slack as well" ticked. Add the two secrets to the list (the token can upload files as the app, nothing else). Dropbox and Slack are tried independently, and either failing fails the run.
- **"Setting it up on GitHub":** point to "The Slack app" for the two Slack secrets.
- **"Operating":**
  - **Refresh the chart now:** as today, and it posts nothing. To post as well, tick the box, or run `gh workflow run update-chart.yml --repo ucgmsim/hpc_gantt_bot -f post_to_slack=true`.
  - **When a scheduled run fails:** "Re-run jobs" repeats the whole run, so if only the Dropbox upload failed, it posts to Slack a second time. Use "Run workflow" with the box unticked instead.
  - **Slack errors in the log:** `not_in_channel` → invite the app to the channel; `channel_not_found` → check `SLACK_CHANNEL_ID`; `invalid_auth` or `token_revoked` → replace `SLACK_BOT_TOKEN` (step 2 and 5 above); `missing_scope` → add the missing permission to the app and reinstall it.

- [ ] **Step 5: The small words**

- `pyproject.toml`: `description = "Draws the team's HPC usage plan as a Gantt chart, uploads it to Dropbox and posts it to Slack"`. Then run `uv lock --check`; expected: no change needed.
- `docs/superpowers/specs/2026-10-20-hpc-usage-gantt-design.md`: under the "Updated 2026-10-22" line add: `**Updated 2026-12-18** *(decided)*: the bot now posts the chart to Slack itself, so the non-goal "any Slack integration in the code" and the "Outside the code" paragraph no longer hold. See [the Slack design](2026-12-18-slack-chart-post-design.md).`

- [ ] **Step 6: Run the checks and commit**

Run: `CHECKS`. Expected: all pass.

```bash
git add .github/workflows/update-chart.yml tests/test_workflows.py README.md pyproject.toml docs/superpowers/specs/2026-10-20-hpc-usage-gantt-design.md
git commit -m "feat: post the chart to Slack from the weekly run, at 9am NZ time"
```

---

### Task 4: Tagging people *(added 2026-12-19)*

**Spec:** the "Tagging people" paragraph of the design.

**Files:**
- Modify: `hpc_gantt.py`, `tests/test_slack.py`, `tests/test_cli.py`
- Modify: `.github/workflows/update-chart.yml`, `tests/test_workflows.py`, `README.md`

**Interfaces:**
- `SlackTarget` gains `mentions: tuple[str, ...] = ()`, left out of the repr.
- `slack_comment(sheet_id: str, updated: datetime, mentions: Sequence[str] = ()) -> str` ends with ` cc <@ID> <@ID>` when there are mentions, and is unchanged when there are none.
- `main`, with `--post-to-slack`, reads the optional `SLACK_MENTION_IDS`: IDs separated by commas or whitespace. Each must match `[UW][A-Z0-9]+` in full. Otherwise it prints `SLACK_MENTION_IDS must hold Slack member IDs, like U012AB3CD` and returns 1 without calling `update_chart`. Unset or empty means no tags.
- The workflow passes `SLACK_MENTION_IDS: ${{ secrets.SLACK_MENTION_IDS }}` to the chart step.

- [x] **Step 1: Failing tests.** In `tests/test_slack.py`: the comment with two IDs ends `the planning sheet>. cc <@U012AB3CD> <@W9ZZZ>`, and the IDs stay out of the target's repr. In `tests/test_cli.py`: `update_chart` posts the tagged comment; `main` reads `" U012AB3CD, W9ZZZ\n"` as two IDs and `""` as none; each of `@Alex`, `U012AB3CD>`, `u012ab3cd` and `U012AB3CD;W1` stops early with the message above. In `tests/test_workflows.py`: the chart step gets each of the four settings.
- [x] **Step 2: Implement**, run `CHECKS`, commit.
- [x] **Step 3: Two tests from the review** that pin existing behaviour: `--no-post-to-slack` is accepted and posts nothing, and the workflow's schedule keeps its `timezone` line.
- [x] **Step 4: README:** how to tag people (find a member ID, set or delete the secret), and the secret in "How it runs".

---

## Rollout

These steps need the user: they touch Slack, secrets and `main`. Claude never sees the token.

- [x] **1. The Slack app (user).** Create and install it from the manifest in Task 3, and copy the bot token. This can be done at any time, even before Task 1.
- [x] **2. Laptop trial (user, once Task 2 is committed).** *Done 2026-12-19: it all worked.* Make a private test channel, invite the app, and run the two "Try it on your laptop" commands from the repo, on this branch. Expected: `Posted the chart to Slack`, and in the channel the chart shows as a picture under the message, whose link opens the sheet.
  - If it fails with `missing_scope`: add `chat:write` to the manifest (in the app's settings and in the README), reinstall the app, and try again.
  - If the link shows as raw text: tell Claude, who changes `slack_comment` and its test.
- [ ] **3. Pull request (Claude, with the user's go-ahead to push).** Push `feat/slack-chart-post`, open the PR, and see the shared CI pass.
- [ ] **4. Secrets and merge (user).** Invite the app to the real channel, set `SLACK_BOT_TOKEN` and `SLACK_CHANNEL_ID` (README step 5) with the real channel's ID, set `SLACK_MENTION_IDS` to tag people, and merge the PR.
- [ ] **5. First real post (Claude, with the user's go-ahead).** `gh workflow run update-chart.yml --repo ucgmsim/hpc_gantt_bot -f post_to_slack=true`, then watch the run. It posts to the real channel, and it proves GitHub accepts the workflow file, `timezone` included. If GitHub refuses the file, apply the fallback in Task 3, step 2, through a second PR.
- [ ] **6. Switch off the old post (user).** Unpublish the Monday workflow in Slack's Workflow Builder, and decide whether to keep the Dropbox share link.
- [ ] **7. The first scheduled run (Claude, when asked).** After the next Monday, check once that the run started at about 08:53 NZ time and posted.
