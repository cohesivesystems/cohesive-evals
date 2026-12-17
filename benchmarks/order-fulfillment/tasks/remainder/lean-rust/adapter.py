"""Run the trusted generic host against disposable databases, independently of the HTTP oracles."""
from contextlib import contextmanager
import json
import re

from prepare import HERE, HOST, SDK
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.http_client import HttpClient
from cohesive_evals.runtime import capture, host, run, wait


def validate(build, revision=SDK):
    """Reject source, executable and model drift before starting or scoring a local build."""
    info = read_json(build / "build.json")
    if info["sdk"] != revision or info["host"] != sha(build / HOST) or info["archive"] != sha(build / "sdk.tar"):
        raise ValueError("SDK or local binary changed")
    for name in ("Parent", "Candidate"):
        if sha(build / (name + ".cohesive")) != info["models"][name]:
            raise ValueError("Deployment changed")
    if info["sources"] != {p.name: sha(p) for p in sorted(HERE.glob("*.lean"))}:
        raise ValueError("Lean declarations changed")
    return info


class Service(HttpClient):
    """One trusted model and database, reusable across cold launches."""

    def __init__(self, db, build, name, model="Candidate"):
        """Create a dedicated database. Each case starts with empty storage or a restored archive."""
        super().__init__("")
        self.db, self.name = db, name
        self.binary = build / HOST
        self.model = build / (model + ".cohesive")
        self.folder = db.output / name
        self.folder.mkdir()
        self.env = dict(COHESIVE_ADDR="127.0.0.1:0",
                        COHESIVE_RESOURCE_primary=(
                            f"postgres://postgres:fixture-only@127.0.0.1:{db.port}/{name}?sslmode=disable"))
        self.pg("createdb", name)

    def pg(self, program, *args):
        """Run a PostgreSQL tool inside this session's evaluator container."""
        return capture("docker", "exec", self.db.container, program, "-U", "postgres", *args)

    def sql(self, text):
        """Use an independent connection and stop on any SQL failure."""
        return self.pg("psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-d", self.name, "-c", text)

    def seed(self, facts):
        """Enable setup only for the one-shot initializer, never for an HTTP worker."""
        path = self.folder / "seed.json"
        dump(path, facts)
        run(self.binary, "seed", self.model, path, env=dict(self.env, COHESIVE_SETUP="1"))

    @contextmanager
    def serve(self, *, runtime=None):
        """Publish only this process's loopback address and reap it on context exit."""
        log = self.folder / "host.log"
        offset = log.stat().st_size if log.exists() else 0
        with host([self.binary, "serve", self.model], self.folder, self.folder, self.env) as process:
            def listening():
                """Ignore the previous launch's readiness message after a restart."""
                with log.open("rb") as stream:
                    stream.seek(offset)
                    return re.search(rb"^listening (http://127[.]0[.]0[.]1:[0-9]+)$", stream.read(), re.M)

            self.url = wait(process, listening, "Rust HTTP readiness").group(1).decode()
            yield

    def http(self, operation="shipping", quantity=None, key="legacy"):
        """Mirror the shipping grader's verb selection and optional JSON quantity."""
        path = f"/orders/{key}/{operation}"
        body = None if quantity is None else dict(quantity=quantity)
        return self.request("GET" if operation == "shipping" else "POST", path, body)

    def get(self, path):
        """Read the public view without inspecting the backing store."""
        return self.request("GET", path)

    def pin(self):
        """Read the deployed storage contract from PostgreSQL."""
        return json.loads(self.sql("SELECT pin FROM cohesive.deployment"))
