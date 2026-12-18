"""Bind only the controlled CLI and MCP to this trial's isolated PostgreSQL loopback."""
from author_database import CONNECTION

TARGET = "warehouse-pick-pages-milli"
ENV = ["-e", f"COHESIVE_PUBLICATION_TARGET={TARGET}", "-e", f"COHESIVE_PUBLICATION_CONNECTION={CONNECTION}"]


def live_server(server, participant, extra=()):
    """Use the same disconnected namespace as the private fixture. Never use host networking."""
    args = list(server["args"])
    index = args.index("--network")
    if args[index + 1] != "none":
        raise ValueError("Unexpected catalog network")
    args[index:index + 2] = ["--network", "container:" + participant, *ENV, *extra]
    return dict(server, args=args)
