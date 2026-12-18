from pathlib import Path

import pytest

WORKFLOWS = sorted(
    (Path(__file__).parent.parent / ".github" / "workflows").glob("*.yml")
)


CHART_WORKFLOW = next(
    path for path in WORKFLOWS if path.name == "update-chart.yml"
).read_text()


def test_both_workflows_are_checked():
    assert [path.name for path in WORKFLOWS] == ["ci.yml", "update-chart.yml"]


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda path: path.name)
def test_every_workflow_limits_its_token(workflow: Path):
    # Without a top-level permissions block a workflow gets the org's default token, which can push to main and
    # start the chart workflow, whose job holds the secrets
    assert any(
        line.startswith("permissions:") for line in workflow.read_text().splitlines()
    )


def test_only_scheduled_runs_post_to_slack_unasked():
    # A run started by hand refreshes Dropbox quietly unless its "Post to Slack" box is ticked
    assert (
        "${{ (github.event_name == 'schedule' || inputs.post_to_slack) && '--post-to-slack' || '--no-post-to-slack' }}"
        in CHART_WORKFLOW
    )
    assert (
        "post_to_slack:\n        description: Post the chart to Slack as well\n        type: boolean\n        default: false\n"
        in CHART_WORKFLOW
    )


@pytest.mark.parametrize(
    "name", ["SHEET_ID", "SLACK_BOT_TOKEN", "SLACK_CHANNEL_ID", "SLACK_MENTION_IDS"]
)
def test_the_chart_step_gets_each_setting(name: str):
    # Without its line a setting arrives empty, and a scheduled run stops with "isn't set" or tags nobody
    assert f"          {name}: ${{{{ secrets.{name} }}}}\n" in CHART_WORKFLOW


def test_the_schedule_is_in_nz_time():
    assert '    - cron: "53 8 * * 1"' in CHART_WORKFLOW
    assert '\n      timezone: "Pacific/Auckland"\n' in CHART_WORKFLOW
