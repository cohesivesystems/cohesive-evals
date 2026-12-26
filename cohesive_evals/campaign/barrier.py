"""Hold a PostgreSQL table lock through an isolated pending-request probe."""

from contextlib import contextmanager
import os
import subprocess

from ..runtime import wait


def _barrier_pid(holder):
    """Wait for a complete psql PID line without blocking on a silent or partial pipe."""
    os.set_blocking(holder.stdout.fileno(), False)
    line = bytearray()

    def read_pid():
        """Accumulate short Docker reads until psql finishes its single result."""
        line.extend(holder.stdout.readline(32))
        if len(line) > 32:
            raise RuntimeError("Unexpected pending barrier response")
        if line.endswith(b"\n"):
            return int(line)

    return wait(holder, read_pid, "pending barrier PID", timeout=8)


def _release_barrier(holder):
    """Roll back on EOF, killing and reaping a stuck client with bounded waits."""
    try:
        holder.stdin.close()
        status = holder.wait(timeout=8)
    except (OSError, subprocess.TimeoutExpired):
        holder.kill()
        holder.wait(timeout=8)
        raise
    finally:
        holder.stdout.close()
    if status:
        raise RuntimeError(f"Pending fulfillment barrier exited with status {status}")


@contextmanager
def table_barrier(container, database, lock):
    """Run a trusted LOCK statement and yield the live psql process and backend PID."""
    command = ["docker", "exec", "-i", container, "psql", "-U", "postgres", "-d", database,
               "-XqAt", "-v", "ON_ERROR_STOP=1"]
    # Popen.__exit__ waits without a deadline, even if an earlier timed wait failed.
    holder = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        sql = ("BEGIN; SET LOCAL lock_timeout='5s'; "
               "SET LOCAL idle_in_transaction_session_timeout='20s'; "
               f"{lock}; SELECT pg_backend_pid();\n")
        holder.stdin.write(sql.encode())
        holder.stdin.flush()
        yield holder, _barrier_pid(holder)
    except BaseException as primary:
        try:
            _release_barrier(holder)
        except Exception as cleanup:
            primary.add_note(f"Pending barrier cleanup failed: {cleanup!r}")
        raise
    else:
        _release_barrier(holder)
