# Only used inside the disposable trial container. Each primary is a direct
# child of this supervisor. Its successor gets a separate physical base backup.
set -eu
sql() {
    psql -XqAt -v ON_ERROR_STOP=1 -U postgres -d postgres -p "$1" -c "$2"
}
primary=5432
directory=$PGDATA
docker-entrypoint.sh postgres "$@" >/tmp/primary.log 2>&1 &
leader=$!
until pg_isready -qh 127.0.0.1 -p "$primary" -U postgres; do sleep 0.2; done
until [ "$(sql "$primary" "SELECT to_regclass('promotion_log')")" = promotion_log ]; do sleep 0.2; done
while true; do
    next=$((primary+1))
    copy=/tmp/standby-$next
    log=$copy.log
    gosu postgres pg_basebackup -U postgres -p "$primary" -D "$copy" -X stream -c fast
    gosu postgres touch "$copy/standby.signal"
    gosu postgres postgres -D "$copy" -p "$next" "$@" \
        -c "primary_conninfo=host=/var/run/postgresql port=$primary user=postgres application_name=shipping_standby" >"$log" 2>&1 &
    follower=$!
    while true; do
        cut=$(sql "$primary" "SELECT pid || ':' || wait_event FROM pg_stat_activity AS target
            WHERE datname='shipping_cut' AND application_name='shipping-cut'
            AND state='active' AND query ILIKE 'COMMIT%' AND wait_event IN ('advisory','SyncRep')
            AND EXISTS (SELECT FROM pg_stat_activity AS controller
                WHERE controller.application_name='shipping-crash-' || target.pid)")
        if [ -n "$cut" ]; then break; fi
        sleep 0.2
    done
    # Keep the selected write blocked until its preceding WAL (or the commit
    # record itself for remote_apply) is durable on the designated standby.
    boundary=$(sql "$primary" "SELECT pg_current_wal_flush_lsn()")
    until [ "$(sql "$next" "SELECT pg_is_in_recovery() AND pg_last_wal_receive_lsn() >= '$boundary'::pg_lsn")" = t ]; do
        sleep 0.05
    done
    stand=$(sql "$next" "SELECT pg_last_wal_receive_lsn() || ':' || pg_last_wal_replay_lsn() || ':' || pg_get_wal_replay_pause_state()")
    received=${stand%%:*}
    rest=${stand#*:}
    replayed=${rest%%:*}
    pause=${rest#*:}
    [ "$leader" -gt 1 ] && [ "$leader" = "$(head -1 "$directory/postmaster.pid")" ] || exit 2
    [ "$follower" = "$(head -1 "$copy/postmaster.pid")" ] || exit 3
    kill -KILL "$leader"
    status=0
    wait "$leader" || status=$?
    [ "$status" = 137 ] || exit 4
    # The old primary stays down. Do not route any client to the new port
    # until promotion has completed and the new timeline is observable.
    if [ "$pause" = paused ]; then sql "$next" "SELECT pg_wal_replay_resume()"; fi
    [ "$(sql "$next" "SELECT pg_promote(true, 15)")" = t ] || exit 5
    sql "$next" "CHECKPOINT"
    sql "$next" "INSERT INTO promotion_log VALUES ($leader,$follower,${cut%:*},'${cut#*:}',
        $status,'$boundary','$received','$replayed','$pause',pg_postmaster_start_time())"
    primary=$next
    directory=$copy
    leader=$follower
    # The final primary stays available for the end-of-trial audit.
    if [ "$primary" -eq 5438 ]; then wait "$leader"; exit 0; fi
done
