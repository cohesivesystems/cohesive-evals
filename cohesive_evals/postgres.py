"""PostgreSQL fixtures, execution-plan capture and failure reports for evaluation probes."""

from __future__ import annotations

import json
import subprocess
import sys
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .qualification import failure
from .runtime import capture

IMAGE = "postgres:17.10-alpine3.24"


@dataclass
class VerificationRun:
    """Optional PostgreSQL fixture and report context, with an initialized failure location."""

    output: Path
    container: str
    port: str = ""
    image_id: str = ""
    condition: str | None = None

    def report(self, records):
        """Persist successful observations with the actual database image identity."""
        (self.output / "report.json").write_text(
            json.dumps(
                {
                    "passed": True,
                    "postgresImage": IMAGE,
                    "postgresImageId": self.image_id,
                    "conditions": records,
                },
                indent=2,
            )
            + "\n"
        )

    def failure(self, error, behavioral):
        """Preserve the original failure, including errors before any scenario starts."""
        record = {
            **({"kind": "behavioral"} if behavioral else failure(error)),
            "condition": self.condition,
            "detail": str(error),
        }
        if behavioral:
            record.update(assertion=error.assertion)
        (self.output / "failure.json").write_text(json.dumps(record, indent=2) + "\n")


@contextmanager
def verification_run(
    output, prefix, behavioral_failure, *, server_args=(), container_args=()
):
    """Start an optional isolated database and always remove it, preserving primary failures."""
    output.mkdir(parents=True, exist_ok=False)
    session = VerificationRun(output, prefix + "-" + uuid.uuid4().hex[:12])
    started = False
    try:
        try:
            session.image_id = capture(
                "docker", "image", "inspect", IMAGE, "--format", "{{.Id}}"
            )
            capture(
                "docker",
                "run",
                *container_args,
                "-d",
                "--name",
                session.container,
                "-e",
                "POSTGRES_PASSWORD=fixture-only",
                "-p",
                "127.0.0.1::5432",
                IMAGE,
                *server_args,
            )
            started = True
            for _ in range(100):
                if (
                    subprocess.run(
                        [
                            "docker",
                            "exec",
                            session.container,
                            "pg_isready",
                            "-h",
                            "127.0.0.1",
                            "-U",
                            "postgres",
                        ],
                        check=False,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=5,
                    ).returncode
                    == 0
                ):
                    break
                time.sleep(0.1)
            else:
                raise RuntimeError("PostgreSQL readiness deadline")
            session.port = capture(
                "docker", "port", session.container, "5432/tcp"
            ).rsplit(":", 1)[1]
            yield session
        finally:
            if started:
                # The image declares PGDATA as a volume. Remove this fixture's
                # anonymous storage even on failure, preserving the original error.
                pending = sys.exc_info()[0] is not None
                try:
                    subprocess.run(
                        ["docker", "rm", "-fv", session.container],
                        stdout=subprocess.DEVNULL,
                        check=True,
                        timeout=30,
                    )
                except Exception as error:
                    if not pending:
                        raise
                    print(f"PostgreSQL cleanup also failed: {error}", file=sys.stderr)
    except behavioral_failure as error:
        session.failure(error, behavioral=True)
        raise
    except Exception as error:
        session.failure(error, behavioral=False)
        raise


def executed_select_plans(container, source):
    """Read auto_explain JSON for SELECTs mentioning a given source from this container's log."""
    log = subprocess.check_output(["docker", "logs", container], stderr=subprocess.STDOUT,
                                  text=True, timeout=30)
    plans = []
    decoder = json.JSONDecoder()
    for chunk in log.split("plan:\n")[1:]:
        record, _ = decoder.raw_decode(chunk.lstrip())
        query = record["Query Text"].lstrip()
        if query.startswith("SELECT") and source in query:
            plans.append(record)
    return plans
