#!/bin/sh
# The login shell sources this file. Explicit invocations run the isolated check.
if [ "$0" != /etc/profile.d/verify-tests.sh ]; then
    trap 'if [ -f /tmp/publication-passed ]; then /bin/sh /etc/profile.d/verify-tests.sh check >&2; fi' EXIT
    return 0
fi

set -eu
cd /work
state=/tmp/publication-passed
fingerprint() {
    if [ ! -d tests ]; then
        echo missing
        return
    fi
    find tests -type d \( -name bin -o -name obj -o -name .git \) -prune -o -type f -print0 |
        LC_ALL=C sort -z | xargs -0 -r sha256sum | sha256sum
}
current=$(fingerprint)
if [ "$1" = remember ]; then
    printf '%s\n' "$current" > "$state"
    exit 0
fi
[ -f "$state" ] || exit 0
[ "$(cat "$state")" != "$current" ] || exit 0

# No database calls or test execution. Rebuild in an independent tree, excluding stale outputs.
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
tar --exclude=bin --exclude=obj --exclude=.git -cf - . | tar -C "$scratch" -xf -
cd "$scratch"
set -- tests/*/*.csproj
if [ "$#" -ne 1 ] || [ ! -f "$1" ]; then
    echo 'LATE_BUILD missing-project'
elif timeout 90 dotnet build "$1" -c Debug --nologo -v:q >build.log 2>&1; then
    echo 'LATE_BUILD passed (compile only, run publication-test for behavior)'
else
    status=$?
    head -c 1600 build.log
    if [ "$status" -eq 124 ]; then
        printf '\nLATE_BUILD timeout\n'
    else
        printf '\nLATE_BUILD failed\n'
    fi
fi
cd /work
if [ "$(fingerprint)" = "$current" ]; then
    printf '%s\n' "$current" > "$state"
fi
