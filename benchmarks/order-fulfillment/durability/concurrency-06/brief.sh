#!/bin/sh
# Run a finite command, retaining its status and full output outside the submission.
log=$(mktemp /tmp/cohesive-run.XXXXXXXX) || exit 1
"$@" >"$log" 2>&1
status=$?
tail -n 20 "$log" | tail -c 3000
printf '\nExit %s. Full log in %s\n' "$status" "$log"
exit "$status"
