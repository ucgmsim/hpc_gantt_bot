from pathlib import Path

import pytest

WORKFLOWS = sorted(
    (Path(__file__).parent.parent / ".github" / "workflows").glob("*.yml")
)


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
