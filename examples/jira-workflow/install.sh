#!/bin/sh
# Add the jira-workflow and its two steps to your workflow store. feature-tdd must be there
# first: run examples/feature-tdd/install.sh with the same scope.
#
#   examples/jira-workflow/install.sh            # user workflow store (~/.orca-planner)
#   examples/jira-workflow/install.sh --project  # this project's .orca-planner only
#
# Set ORCA_PLANNER to run another build, e.g. ORCA_PLANNER="uv run orca-planner".
set -eu
here=$(cd "$(dirname "$0")" && pwd)
cli=${ORCA_PLANNER:-orca-planner}
scope=--user
[ "${1:-}" = "--project" ] && scope=
for file in "$here"/steps/*.yaml; do
  $cli step-definition create "$(basename "$file" .yaml)" --from "$file" $scope --yes
done
$cli workflow create jira-workflow --from "$here/jira-workflow.yaml" $scope --yes
