# Posting the chart to Slack: design

2026-12-18 · Approved by the user. This adds to the [chart design of 2026-10-20](2026-10-20-hpc-usage-gantt-design.md) and replaces its non-goal "no Slack integration in the code".

**Tags:**
- *(decided)*: the user decided it.
- *(Claude's call)*: decided by Claude; the user may still change it.

## Why

The chart reaches the team through a separate Slack workflow that posts the chart's Dropbox link every Monday. Slack was meant to show the picture from that link, and it never does. The two halves also run on their own clocks, so Slack posts the link whether or not that morning's chart was made.

The weekly run should post the chart itself, as a picture in the message *(decided)*.

## Goals

- **The chart shows in the message**, every time, without anyone clicking a link.
- **One run does both jobs:** a message goes out only after a fresh chart was drawn.
- **Still simple:** no new dependency, no server, no state.

## Non-goals

- Reminders, idle alerts or any other Slack behaviour. *(Changed 2026-12-19: the message can tag people; see "Tagging people".)*
- Reading anything from Slack.
- Changing the chart, the sheet rules or the Dropbox upload. The chart still goes to `dropbox:/QuakeCoRE/hpc_usage_gantt.png`.

## Anti-goals

- **A stale or broken chart posted as new.** If the sheet can't be read, nothing is posted.
- **The same chart posted twice.** The script doesn't retry the Slack calls.
- **Secrets or team details in the public log.** The token and channel never reach the log, and Slack errors are logged only by Slack's short error code.

## Approaches

1. **Upload the PNG to Slack as a file** *(decided)*. The script sends the picture through Slack's file API with a bot token. It shows as an ordinary attached image and depends on nothing outside Slack. It needs a small Slack app in the workspace.
2. **A Slack app's webhook with an image block.** A webhook can't carry a file; it can only tell Slack to fetch a picture from a public link. That keeps the dependence on Slack reading the Dropbox link, and it needs a Slack app anyway.
3. **A webhook that starts a Workflow Builder workflow.** It needs no app, but it passes only text, so the picture still depends on Slack previewing a link. It fixes the timing and nothing else.

## How it works

**The Slack app.** The user creates it from a manifest kept in the README, installs it in the workspace and invites it to the channel *(Claude's call)*. It has a bot user and one permission, `files:write`. Tokens never go through Claude or the repo. The user can install apps in the workspace *(confirmed 2026-12-18)*.

**Secrets.** Two more in the `dropbox` environment: `SLACK_BOT_TOKEN` and `SLACK_CHANNEL_ID`. The environment keeps its name, so the existing secrets and its main-only rule stay as they are *(Claude's call)*.

**The script** gets a `--post-to-slack` option, off by default so that laptop trials never post by accident *(Claude's call)*.
- With it, the script needs `SLACK_BOT_TOKEN` and `SLACK_CHANNEL_ID` in the environment, and stops before doing anything if either is missing.
- It posts with `requests`, which the script already uses, in Slack's three steps: ask for an upload address (`files.getUploadURLExternal`), send the PNG's bytes there, then share the file in the channel with the message text (`files.completeUploadExternal`).
- `--no-upload` still skips Dropbox only, so `--no-upload --post-to-slack` tries Slack on its own.

**The message** *(Claude's call)*: the chart, titled "HPC usage plan", under one line of text such as:

> HPC usage plan, updated Mon 21 Dec. Add or change your runs in the planning sheet.

"The planning sheet" links to the sheet. The link goes only into the Slack message, never into the log.

**Tagging people** *(decided 2026-12-19)*: the message can end with a tag for one or more people, so that Slack notifies them of each post:

> HPC usage plan, updated Mon 21 Dec. Add or change your runs in the planning sheet. cc @Alex

- **Wording** *(decided)*: "cc", at the end. It's a heads-up, not a request.
- **Who** *(Claude's call, approved)*: an optional secret, `SLACK_MENTION_IDS`, holds their Slack member IDs, separated by commas or spaces. With no secret, nobody is tagged. The repo and its log are public, so a colleague's ID goes in neither; hard-coding it or adding a column to the sheet were the alternatives.
- **Safety** *(Claude's call, approved)*: only values shaped like member IDs are accepted. Anything else stops the run before it does anything, with a message that doesn't repeat the value. The IDs are never printed.
- **Notifications:** Slack notifies a tagged person only if they are in the channel.
- **Trial done 2026-12-19:** the user posted to the test channel with their own member ID, and the tag worked.

**Failures** *(Claude's call)*: Dropbox and Slack are tried independently. If either fails, the other still happens, and the run fails so that GitHub emails someone.

**The workflow** *(Claude's call)*:
- **Scheduled runs post.** The schedule moves to about 9am on Mondays, the time of today's Slack post. GitHub's schedule takes a `timezone` key beside `cron`, so `timezone: "Pacific/Auckland"` keeps it at 9am through daylight saving *(syntax checked against GitHub's docs, 2026-12-18)*.
- **The "Run workflow" button gets a "Post to Slack" tick box, unticked by default.** A manual run then refreshes Dropbox quietly, as it does now, unless the box is ticked.

**Afterwards, in Slack** *(the user does this)*: switch off the Monday Workflow Builder workflow once the first post from GitHub looks right.

## Trying it

1. The user runs the script on the laptop with `--no-upload --post-to-slack` against a private test channel, and checks the picture shows in the message.
2. After the merge, a manual run with the box ticked posts to the real channel.

## Left to the builder

- The function's shape, timeouts and error wording, following `rclone_upload` and its tests (a fake in place of the network).
- Tests: the three Slack calls in order, each failure path, the missing-secret check, and the new option.
- The README: the Slack app's manifest and setup steps, the new secrets, the new option, and the rewritten "share link and Slack workflow" section.
- The message's link uses Slack's `<url|text>` form. The laptop trial checks that it renders, and that `files:write` alone is enough to share the file in the channel. Slack's docs list only that permission for both upload calls; if Slack answers `missing_scope`, add `chat:write` to the manifest and reinstall the app. **Trial done 2026-12-19:** the user posted to a private test channel from the laptop and reported that it all worked, so `files:write` was enough.

## Open

- **The Dropbox share link.** Slack no longer needs it. Whether to keep it for people who bookmark it or remove it in Dropbox is the user's choice.
- **The Dropbox token** is a separate change with no code in it. The new token is the refresh token of an rclone `dropbox` remote on another machine *(the user, 2026-12-18)*. The user sets the `DROPBOX_REFRESH_TOKEN` secret themselves, so the token is never written to a file or shown to Claude, and a manual run then checks it. **Done 2026-12-18:** the manual run succeeded and the chart in the team Dropbox carried that run's time.
