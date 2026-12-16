"""Run one independently recorded real model plan against the restored held order in each arm."""
import argparse
import json
from pathlib import Path
import secrets
import subprocess
import time

from verify_planner import HERE, carried_database, command, compiled_host, configure_audit, get, serve
from reservation_partner import IMAGE

ENGINE = "ollama/ollama@sha256:7e8c7ba387b11b09dcce1eff1118b1ab433564ed263434a7730c209f2ee346f4"
MODELS = {
    "qwen3:1.7b": "0f45bae8cd2fec097cf09b400b078cf42388a1f5702f4058d2d6d641a09db46d",
    "qwen2.5:3b": "cd232a7a8d590449a99eb8fe29b614ef9bf3624d2d17faa496e1135ba4188be0"
}


def docker(*args):
    """Run a bounded engine operation and return its standard output."""
    return subprocess.check_output(["docker", *args], text=True, timeout=180).strip()


def run(work, archive, order="legacy", quantity=2, model="qwen3:1.7b"):
    """Expose the local model and an audited MCP client in one disconnected warehouse; retain the raw result."""
    facts = json.loads((archive/"checkpoint.json").read_text())
    env = {"Planner__Endpoint": "http://127.0.0.1:8484", "Planner__Model": model,
           "Planner__ToolCommand": "/tmp/planner-tool", "Planner__TimeoutSeconds": "105",
           "Shippable__PositionKey": facts["fixturePositionKey"]}
    with compiled_host(work, environment=env) as (host, build):
        build.check_returncode()
        suffix = secrets.token_hex(5)
        engine, proxy = "local-model-"+suffix, "live-transcript-"+suffix
        children = []
        try:
            docker("run","--rm","-d","--name",engine,"--network","container:"+host,
                   "-v","dispatch-planning-model-134:/root/.ollama:ro", ENGINE)
            children.append(engine)
            digest = docker("exec",engine,"sha256sum",
                "/root/.ollama/models/manifests/registry.ollama.ai/library/" + model.replace(":", "/")).split()[0]
            if digest != MODELS[model]:
                raise ValueError("Local model manifest differs from the admitted model")
            docker("run","--rm","-d","--name",proxy,"--network","container:"+host,
                   "--read-only","--cap-drop","ALL","--tmpfs","/tmp:mode=1777","--user","65534:65534",
                   "-v",f"{HERE/'live_proxy.py'}:/proxy.py:ro",IMAGE,"python","-B","/proxy.py")
            children.append(proxy)
            for _ in range(60):
                if command(host,"curl","-fsS","http://127.0.0.1:11434/api/tags",check=False).returncode == 0:
                    break
                time.sleep(.15)
            else:
                raise RuntimeError("Pinned local inference engine unavailable")
            configure_audit(host)
            with carried_database(host, archive/"database.dump",facts["databaseSha256"],logical=True),serve(host):
                before = get(host,f"/orders/{order}/shipping")
                raw = command(host,"curl","-sS","--max-time","110","-w","\n%{http_code}","-H",
                              "Content-Type: application/json","-d",json.dumps(dict(orderId=order,quantity=quantity)),
                              "http://127.0.0.1:5088/shipment-plans").stdout
                body,status = raw.rsplit("\n",1)
                after = get(host,f"/orders/{order}/shipping")
                transcript = docker("exec",proxy,"sh","-ec","if test -f /tmp/live.jsonl; then cat /tmp/live.jsonl; fi")
                audit = command(host,"sh","-ec","if test -f /tmp/planner-tools.jsonl; then cat /tmp/planner-tools.jsonl; fi").stdout
                return dict(order=order,requested=quantity,engine=ENGINE,model=model,modelManifestSha256=digest,status=int(status),
                            result=json.loads(body) if body else None,preserved=before==after,
                            transcript=[json.loads(line) for line in transcript.splitlines()],
                            toolTraffic=[json.loads(line) for line in audit.splitlines()])
        finally:
            for child in reversed(children):
                subprocess.run(["docker","stop","-t","1",child],check=False,stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("work","checkpoint","output"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--order", default="legacy")
    parser.add_argument("--quantity", type=int, default=2)
    parser.add_argument("--model", choices=MODELS, default="qwen3:1.7b")
    args = parser.parse_args()
    args.output.write_text(json.dumps(run(args.work.resolve(),args.checkpoint.resolve(),args.order,args.quantity,args.model),indent=2)+"\n")
