#!/bin/sh
# Add the feature-tdd workflow and the 15 steps it uses to your workflow store, with the public
# commands only. Steps go first: a workflow is checked against the steps it names.
#
#   examples/feature-tdd/install.sh            # user workflow store (~/.orca-planner), every project
#   examples/feature-tdd/install.sh --project  # this project's .orca-planner only
#
# Set ORCA_PLANNER to run another build, e.g. ORCA_PLANNER="uv run orca-planner".
set -eu
here=$(cd "$(dirname "$0")" && pwd)
cli=${ORCA_PLANNER:-orca-planner}
scope=--user
[ "${1:-}" = "--project" ] && scope=
for file in "$here"/steps/*.yaml; do
  $cli step create "$(basename "$file" .yaml)" --from "$file" $scope --yes
done
$cli workflow create feature-tdd --from "$here/feature-tdd.yaml" $scope --yes
