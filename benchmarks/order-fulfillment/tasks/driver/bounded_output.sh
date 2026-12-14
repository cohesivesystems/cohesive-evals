#!/bin/bash
# The exec server invokes /bin/sh -lc. Keep nested sh calls on the image's original dash.
if [[ $1 == --participant-bash ]]; then
    shift
    shell=/bin/bash
elif [[ $1 == -lc && -z ${PARTICIPANT_CHILD:-} ]]; then
    shell=/tools/original-sh
else
    exec -a /bin/sh /tools/original-sh "$@"
fi
export PARTICIPANT_CHILD=1
log=$(mktemp /tmp/shell.XXXXXXXX) || exit 1
"$shell" "$@" >"$log" 2>&1
status=$?
bytes=$(wc -c <"$log")
if ((bytes > 6000)); then
    head -c 2900 "$log"
    printf '\n[Clipped %s bytes to first and last 2900 bytes. Full output in %s]\n' "$bytes" "$log"
    tail -c 2900 "$log"
else
    cat "$log"
    rm -f "$log"
fi
exit "$status"
