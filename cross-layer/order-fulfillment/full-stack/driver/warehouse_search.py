"""Provide a private Elasticsearch fixture on the participant's disconnected loopback network."""
from contextlib import contextmanager
import json
import secrets
import subprocess
import time

IMAGE = "docker.elastic.co/elasticsearch/elasticsearch@sha256:b21843a4a2efafcb0475ead137ce0a669fca412739694de833a2697f121a87b9"
URL = "http://127.0.0.1:9200"


def request(host, path):
    """Fetch a search response through the same network namespace as the application."""
    result = subprocess.run(["docker","exec",host,"curl","-sS","--max-time","3","-w","\n%{http_code}",URL+path],
                            text=True,capture_output=True,timeout=8)
    if result.returncode:
        raise ConnectionError(result.stderr)
    body,status = result.stdout.rsplit("\n",1)
    return int(status),json.loads(body) if body else None


@contextmanager
def warehouse_search(host):
    """Start a bounded cluster for one participant and remove its anonymous storage on exit."""
    network = subprocess.check_output(["docker","inspect","-f","{{.HostConfig.NetworkMode}}",host],text=True).strip()
    if network != "none":
        raise ValueError("The warehouse cluster requires a disconnected participant")
    name = "warehouse-es-"+secrets.token_hex(5)
    subprocess.run(["docker","run","-d","--name",name,"--network","container:"+host,"--cpus","2","--memory","2g",
                    "--memory-swap","2g","-e","discovery.type=single-node","-e","network.host=127.0.0.1",
                    "-e","xpack.security.enabled=false","-e","ES_JAVA_OPTS=-Xms1g -Xmx1g",IMAGE],
                   check=True,stdout=subprocess.DEVNULL)
    try:
        deadline = time.monotonic()+90
        while time.monotonic()<deadline:
            try:
                status,value = request(host,"/_cluster/health")
                if status==200 and value.get("status") in ("yellow","green"):
                    break
            except ConnectionError:
                pass
            time.sleep(.25)
        else:
            raise RuntimeError("External search cluster did not become ready")
        yield name
    finally:
        subprocess.run(["docker","rm","-fv",name],check=True,stdout=subprocess.DEVNULL)
