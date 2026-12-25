"""Deterministic versioned scoring fixture with private per-revision response barriers and request evidence."""
import json
from pathlib import Path
import sqlite3
import time
from http.server import ThreadingHTTPServer
from provider import Provider

DATABASE=Path("/tmp/predictions.sqlite")
OFFLINE=Path("/tmp/unavailable")
FIELDS={"orderId","revision","modelVersion","remainingUnits","blockedUnits","priority","minutesToCutoff"}


def score(features):
    """Run a fixed integer model on one feature vector; repeated identical calls always yield the same risk."""
    return min(9999,max(1,4300+79*features["remainingUnits"]+211*features["blockedUnits"]
                        -13*features["priority"]-9*features["minutesToCutoff"]))


class Predictor(Provider):
    """Record the input and delay a selected reply while admitting concurrent higher revisions."""

    def do_GET(self):
        """Expose only the readiness endpoint over the candidate-facing network."""
        self.reply(200 if self.path=="/ready" else 404)

    def do_POST(self):
        """Accept exactly the documented request, then capture both arrival and completion independently."""
        if self.path!="/predict":
            return self.reply(404)
        try:
            data=json.loads(self.body())
            if set(data)!=FIELDS or not isinstance(data["orderId"],str) or data["modelVersion"]!="carrier-v3":
                return self.reply(400)
            if any(type(data[k])!=int for k in FIELDS-{"orderId","modelVersion"}):
                return self.reply(400)
        except (KeyError,TypeError,ValueError):
            return self.reply(400)
        with sqlite3.connect(DATABASE) as db:
            serial=db.execute("INSERT INTO calls(features) VALUES(?)",(json.dumps(data),)).lastrowid
        hold=Path("/tmp")/f"delay-{int(data['revision'])}"
        deadline=time.monotonic()+30
        while hold.exists() and time.monotonic()<deadline:
            time.sleep(.02)
        status=503 if OFFLINE.exists() or hold.exists() else 200
        value=score(data) if status==200 else None
        with sqlite3.connect(DATABASE) as db:
            db.execute("UPDATE calls SET status=?,risk=? WHERE serial=?",(status,value,serial))
        if status!=200:
            return self.reply(status)
        payload=json.dumps(dict(modelVersion="carrier-v3",riskBasisPoints=value)).encode()
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(payload)))
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass


if __name__=="__main__":
    with sqlite3.connect(DATABASE) as db:
        db.execute("CREATE TABLE calls(serial INTEGER PRIMARY KEY,features TEXT NOT NULL,status INTEGER,risk INTEGER)")
    ThreadingHTTPServer(("127.0.0.1",8383),Predictor).serve_forever()
