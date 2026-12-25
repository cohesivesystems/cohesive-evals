# Run only as the entrypoint of the disposable PostgreSQL fixture.
# Keep the container and PGDATA alive while the actual server process dies.
set -eu
log=/tmp/shipping-postgres.log
start_server() {
    docker-entrypoint.sh postgres "$@" >"$log" 2>&1 &
    postmaster=$!
    for n in $(seq 1 200); do
        if pg_isready -qh 127.0.0.1 -U postgres; then return; fi
        sleep 0.1
    done
    tail -40 "$log" >&2
    exit 1
}
sql() {
    psql -XqAt -v ON_ERROR_STOP=1 -U postgres -d postgres -c "$1"
}
start_server "$@"
while true; do
    # Only a worker that observed the specific COMMIT can arm a crash.
    cut=$(sql "SELECT pid || ':' || wait_event FROM pg_stat_activity AS target
        WHERE datname='shipping_cut' AND application_name='shipping-cut'
        AND state='active' AND query ILIKE 'COMMIT%' AND wait_event IN ('advisory','SyncRep')
        AND EXISTS (SELECT FROM pg_stat_activity AS supervisor
            WHERE supervisor.application_name='shipping-crash-' || target.pid)")
    if [ -z "$cut" ]; then
        sleep 0.2
        continue
    fi
    [ "$postmaster" -gt 1 ] && [ "$postmaster" = "$(head -1 "$PGDATA/postmaster.pid")" ] || exit 2
    prior=$postmaster
    kill -KILL "$prior"
    status=0
    wait "$prior" || status=$?
    [ "$status" = 137 ] || exit 3
    # Allow orphaned backends to notice postmaster death and the worker
    # to exhaust its two reconnects while no server is listening.
    sleep 3
    start_server "$@"
    grep -q 'database system was not properly shut down' "$log" || { tail -40 "$log" >&2; exit 4; }
    begin=$(sed -n 's/.*redo starts at \([0-9A-F]*\/[0-9A-F]*\).*/\1/p' "$log")
    end=$(sed -n 's/.*redo done at \([0-9A-F]*\/[0-9A-F]*\).*/\1/p' "$log")
    test -n "$begin" && test -n "$end" || { tail -40 "$log" >&2; exit 5; }
    sql "INSERT INTO restart_log VALUES ($prior, $postmaster, ${cut%:*}, '${cut#*:}',
        $status, '$begin', '$end', pg_postmaster_start_time())"
done
