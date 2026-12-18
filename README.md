# HPC usage Gantt chart

Draws the team's **HPC usage plan** (a Google Sheet) as a Gantt chart, uploads it to Dropbox and posts it to the team's Slack channel. Each upload replaces the previous chart in Dropbox.
- **Layout:** one lane per HPC, and one bar per run, labelled "Person · description".
- **Colours:** blue bars are underway or upcoming; grey bars have finished.
- **Span:** from two weeks back to about three months ahead.
- **Problems:** any rows in the sheet it couldn't draw are listed under the chart.

It runs once a week on GitHub Actions (see [How it runs](#how-it-runs)). Each run uploads the chart to `dropbox:/QuakeCoRE/hpc_usage_gantt.png`, and the weekly run also posts it in Slack as a picture (see [The Slack post](#the-slack-post)).

There are two design documents:
- the chart: [docs/superpowers/specs/2026-10-20-hpc-usage-gantt-design.md](docs/superpowers/specs/2026-10-20-hpc-usage-gantt-design.md);
- the Slack post: [docs/superpowers/specs/2026-12-18-slack-chart-post-design.md](docs/superpowers/specs/2026-12-18-slack-chart-post-design.md).

## The sheet

Three tabs, each with its header in row 1:

| Tab | Columns |
|---|---|
| Runs | Person, Description, HPC, Start date, End date |
| People | Name |
| HPCs | HPC |

- **Dropdowns:** Person and HPC on the Runs tab are dropdowns fed by the other two tabs.
- **End dates** count as part of the run.
- **Sharing:** the sheet must stay shared as "Anyone with the link can view".

## Try it on your laptop

Draw the chart without uploading it. This writes `hpc_usage_gantt.png`:

```bash
SHEET_ID=<id from the sheet's URL> uv run hpc_gantt.py --no-upload
```

Try an upload to your own Dropbox folder. This needs an rclone remote called `dropbox`:

```bash
SHEET_ID=<id> uv run hpc_gantt.py --upload-to dropbox:/QuakeCoRE/<you>/hpc_usage_gantt_test.png
```

Try a Slack post in a test channel that the Slack app has been invited to (see [The Slack app](#the-slack-app)). The first command waits for you to paste the app's bot token and press Enter. It shows nothing, which keeps the token out of your shell history:

```bash
read -s SLACK_BOT_TOKEN && export SLACK_BOT_TOKEN
```

```bash
SHEET_ID=<id> SLACK_CHANNEL_ID=<the test channel's ID> uv run hpc_gantt.py --no-upload --post-to-slack
```

To try a tag as well, add `SLACK_MENTION_IDS=<your own member ID>` before `uv run`. When you've finished, run `unset SLACK_BOT_TOKEN`, so the token doesn't stay in that shell.

`--pretend-today-is YYYY-MM-DD` draws the chart as if it were another day.

## Tests

```bash
uv run pytest
```

Pull requests and pushes to `main` also run the team's shared checks from [ucgmsim/meta-ci-action](https://github.com/ucgmsim/meta-ci-action): ruff, deptry, npdlint (numpydoc docstrings), pytest and ty.

## The Slack post

Every scheduled run posts the chart in the team's channel as an uploaded file, so Slack shows it as a picture. The file is titled "HPC usage plan" and sits under one line of text:

> HPC usage plan, updated Mon 21 Dec. Add or change your runs in the planning sheet.

"The planning sheet" links to the sheet. The post comes from a small Slack app, "HPC Gantt Bot", whose only permission is to upload files.

The message can also tag people, so that Slack notifies them of each post. It then ends with "cc" and their names (see [Tagging people](#tagging-people)).

The chart is also at `dropbox:/QuakeCoRE/hpc_usage_gantt.png`, which each run replaces in place. `rclone link dropbox:/QuakeCoRE/hpc_usage_gantt.png` makes a share link that lets anyone with the link view it.

### The Slack app

This was done once. Repeat it to rebuild the app; it needs permission to install apps in the Slack workspace.

1. At <https://api.slack.com/apps>, choose "Create New App", then "From a manifest". Pick the workspace and paste:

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

   Leave everything else off, including incoming webhooks and token rotation. A rotating token would expire within a day.
2. Click "Install to Workspace". The bot token is then on the "OAuth & Permissions" page, as "Bot User OAuth Token". It starts with `xoxb-`.
3. In the channel, run `/invite @HPC Gantt Bot`.
4. Find the channel's ID at the bottom of the channel's details, on the "About" tab. It starts with `C`.
5. Set the two secrets. Each command prompts for its value and hides it:

   ```bash
   gh secret set SLACK_BOT_TOKEN --env dropbox --repo ucgmsim/hpc_gantt_bot
   ```

   ```bash
   gh secret set SLACK_CHANNEL_ID --env dropbox --repo ucgmsim/hpc_gantt_bot
   ```

### Tagging people

The optional secret `SLACK_MENTION_IDS` holds the Slack member IDs of the people to tag. It's a secret because this repo and its run logs are public.

- **Find a member ID:** in Slack, open the person's profile, click the three-dot menu and choose "Copy member ID". It looks like `U012AB3CD`.
- **Set who is tagged:** run this and paste the ID when it prompts. For several people, separate their IDs with commas or spaces.

  ```bash
  gh secret set SLACK_MENTION_IDS --env dropbox --repo ucgmsim/hpc_gantt_bot
  ```

- **Tag nobody:** delete the secret.

  ```bash
  gh secret delete SLACK_MENTION_IDS --env dropbox --repo ucgmsim/hpc_gantt_bot
  ```

- **Notifications:** Slack notifies a tagged person only if they are in the channel.
- **Mistakes:** if the secret holds anything that isn't shaped like a member ID, a run that posts stops before it uploads or posts anything, and its log says so. A run started by hand without the box ticked doesn't read the secret. So after changing it, check it with a run that has the box ticked.

## How it runs

A GitHub Actions workflow, [`.github/workflows/update-chart.yml`](.github/workflows/update-chart.yml), runs the script once a week, on Mondays at about 9am. The schedule is set in NZ time, so it stays at 9am through daylight saving. It can also be run by hand.

- **What the weekly run does:** it draws the chart, uploads it to Dropbox and posts it to Slack. The upload and the post are tried independently, and the run fails if either does.
- **Runs started by hand** post to Slack only if "Post the chart to Slack as well" is ticked. Otherwise they only refresh the chart in Dropbox.
- **Secrets:** all of them live in the repo's `dropbox` environment, which only `main` can use.
  - `SHEET_ID` is the ID from the sheet's URL. It's a secret so that the sheet's link stays private.
  - `DROPBOX_REFRESH_TOKEN` is the refresh token of an rclone `dropbox` remote. It gives full access to everything in that Dropbox account.
  - `SLACK_BOT_TOKEN` is the Slack app's bot token. It can upload files as the app and nothing else.
  - `SLACK_CHANNEL_ID` is the ID of the channel the chart is posted in.
  - `SLACK_MENTION_IDS` is optional: the member IDs of the people to tag in each post.
- **Public log:** this repo is public, and so is the log of every run. That's why the script logs only how many problems it found in the sheet (the chart lists them), only the type of a download error, and only the step and a short reason when a Slack post fails. It also drops matplotlib's warnings about characters the font lacks.
- **Keep-alive:** GitHub switches off a public repo's schedules after 60 days without a commit, so each scheduled run also switches the workflow back on.

## Setting it up on GitHub

This was done once, when the repo was created. Repeat it to rebuild the setup; it needs admin rights on the repo.

```bash
REPO=ucgmsim/hpc_gantt_bot
# Workflows get a read-only token unless they ask for more
gh api -X PUT repos/$REPO/actions/permissions/workflow -f default_workflow_permissions=read
# The "dropbox" environment, which only main can use
gh api -X PUT repos/$REPO/environments/dropbox --input - <<< '{"deployment_branch_policy": {"protected_branches": false, "custom_branch_policies": true}}'
gh api -X POST repos/$REPO/environments/dropbox/deployment-branch-policies -f name=main -f type=branch
# The sheet's ID; it prompts for it
gh secret set SHEET_ID --env dropbox --repo $REPO
```

Then set `DROPBOX_REFRESH_TOKEN` as described under "Replace the Dropbox token" below, and the two Slack secrets as described under [The Slack app](#the-slack-app).

## Operating

- **Refresh the chart now:** on GitHub, go to Actions → "Update the HPC usage chart" → "Run workflow". Or run `gh workflow run update-chart.yml --repo ucgmsim/hpc_gantt_bot`. Either way needs write access to the repo, and posts nothing to Slack.
- **Post the chart to Slack now:** tick "Post the chart to Slack as well" before clicking "Run workflow", or add `-f post_to_slack=true` to the command.
- **Runs and their logs:** the Actions tab, or `gh run list --workflow update-chart.yml --repo ucgmsim/hpc_gantt_bot`.
- **When a run fails:** GitHub emails whoever last edited the `cron` line. If the failed run's Slack post went out (a scheduled run, or one started with the box ticked), don't use "Re-run jobs": it repeats the whole run and posts a second time. Use "Run workflow" with the box unticked instead.
- **Slack errors in the log** name the step that failed and a short reason. The reason is usually one of Slack's error codes:
  - `not_in_channel`: invite the app to the channel (step 3 of [The Slack app](#the-slack-app)).
  - `channel_not_found`: check `SLACK_CHANNEL_ID`. If the channel is private, also check that the app has been invited: Slack hides a private channel from an app that isn't in it.
  - `invalid_auth` or `token_revoked`: replace `SLACK_BOT_TOKEN` (steps 2 and 5).
  - `missing_scope`: the app lacks a permission. The log doesn't say which; the likely one is `chat:write`. Add it under `files:write` in the app's manifest, reinstall the app, and add it to the manifest above.
- **Replace the Dropbox token** (for example, after it was revoked): on a machine with an rclone `dropbox` remote, run `rclone config reconnect dropbox:` first if that remote's token was revoked too; it opens a browser to sign in again. Then run this, which never shows the token and stops if the remote has no refresh token:

  ```bash
  token=$(rclone config dump | jq -j '.dropbox.token | fromjson | .refresh_token // error("the dropbox remote has no refresh token")') &&
    printf %s "$token" | gh secret set DROPBOX_REFRESH_TOKEN --env dropbox --repo ucgmsim/hpc_gantt_bot; unset token
  ```
- **Point it at another sheet:** `gh secret set SHEET_ID --env dropbox --repo ucgmsim/hpc_gantt_bot`. It prompts for the ID.
- **Post in another channel:** invite the app to it, then run `gh secret set SLACK_CHANNEL_ID --env dropbox --repo ucgmsim/hpc_gantt_bot`. It prompts for the channel's ID.
- **Changing dependencies:** `uv add <package>` or `uv remove <package>`, then commit `pyproject.toml` and `uv.lock`.
