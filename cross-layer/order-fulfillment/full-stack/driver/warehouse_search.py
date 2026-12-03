"""Provide a private Elasticsearch fixture on the participant's disconnected loopback network."""
from contextlib import contextmanager
import gzip
import hashlib
import json
import secrets
import shutil
import tempfile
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
def warehouse_search(host, *, archive=None, digest=None, final_dump=None):
    """Start a bounded cluster for one participant and remove its anonymous storage on exit."""
    network = subprocess.check_output(["docker","inspect","-f","{{.HostConfig.NetworkMode}}",host],text=True).strip()
    if network != "none":
        raise ValueError("The warehouse cluster requires a disconnected participant")
    name = "warehouse-es-"+secrets.token_hex(5)
    subprocess.run(["docker","run","-d","--name",name,"--network","container:"+host,"--cpus","2","--memory","2g",
                    "--memory-swap","2g","-e","discovery.type=single-node","-e","network.host=127.0.0.1",
                    "-e","path.repo=/tmp/warehouse-backup","-e","xpack.security.enabled=false","-e","ES_JAVA_OPTS=-Xms1g -Xmx1g",IMAGE],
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
        if archive:
            restore(name,archive,digest)
        yield name
        if final_dump:
            save(name,final_dump)
    finally:
        subprocess.run(["docker","rm","-fv",name],check=True,stdout=subprocess.DEVNULL)


def admin(node,method,path,body):
    """Execute a fixture-only repository operation inside the isolated search node, even when its app is paused."""
    result=subprocess.run(["docker","exec",node,"curl","--fail-with-body","-sS","--max-time","90","-X",method,
                           "-H","Content-Type: application/json",*(["-d",json.dumps(body)] if body is not None else []),URL+path],
                          text=True,capture_output=True,timeout=100)
    if result.returncode:
        raise RuntimeError(f"Elasticsearch {method} {path}: {result.stdout} {result.stderr}")
    return json.loads(result.stdout)


def repository(node):
    """Register the node's private filesystem snapshot repository."""
    admin(node,"PUT","/_snapshot/warehouse",{"type":"fs","settings":{"location":"/tmp/warehouse-backup/store"}})


def save(node,output):
    """Capture all participant-owned indices and aliases through the native snapshot protocol."""
    repository(node)
    result=admin(node,"PUT","/_snapshot/warehouse/checkpoint?wait_for_completion=true",
                 {"indices":"*,-.*","include_global_state":False,"feature_states":["none"]})
    if result["snapshot"]["state"]!="SUCCESS":
        raise RuntimeError(f"Incomplete warehouse snapshot: {result}")
    with tempfile.TemporaryFile() as tar:
        subprocess.run(["docker","cp",node+":/tmp/warehouse-backup/store","-"], stdout=tar,check=True,timeout=120)
        tar.seek(0)
        with gzip.open(output,"xb") as compressed:
            shutil.copyfileobj(tar,compressed)


def restore(node,archive,digest):
    """Restore a hash-verified evaluator archive into a new empty node and wait for all shards."""
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream,"sha256").hexdigest()!=digest:
            raise ValueError("Warehouse snapshot SHA-256 differs from checkpoint")
        stream.seek(0)
        subprocess.run(["docker","exec",node,"mkdir","-p","/tmp/warehouse-backup"],check=True)
        with tempfile.TemporaryFile() as tar, gzip.GzipFile(fileobj=stream) as compressed:
            shutil.copyfileobj(compressed,tar)
            tar.seek(0)
            subprocess.run(["docker","cp","-",node+":/tmp/warehouse-backup"],stdin=tar,check=True,timeout=120)
        subprocess.run(["docker","exec","--user","0",node,"chown","-R","1000:0","/tmp/warehouse-backup/store"],check=True)
    repository(node)
    result=admin(node,"POST","/_snapshot/warehouse/checkpoint/_restore?wait_for_completion=true",
                 {"include_global_state":False,"include_aliases":True,"feature_states":["none"]})
    if result["snapshot"]["shards"]["failed"]:
        raise RuntimeError(f"Warehouse snapshot restore failed: {result}")
    # The restored snapshot stays available only to the evaluator outside the node.
    admin(node,"DELETE","/_snapshot/warehouse/checkpoint",None)
