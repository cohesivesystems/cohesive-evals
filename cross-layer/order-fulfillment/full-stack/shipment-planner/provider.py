"""Serve deterministic planner transcripts on the isolated product inference gateway."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
import time

ROOT = Path("/tmp")
LOCK = Lock()


class Gateway(BaseHTTPRequestHandler):
    """Implement the established chat-completions contract and record unmodified product requests."""

    def do_POST(self):
        """Return one tool request or one model proposal, including evaluator-controlled failure cases."""
        if self.path != "/v1/chat/completions":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 131072:
                raise ValueError("Invalid body size")
            request = json.loads(self.rfile.read(length))
            messages = request["messages"]
            user = json.loads(next(m["content"] for m in messages if m["role"] == "user"))
            if request["model"] != "dispatch-planner":
                raise ValueError("Unknown planner model")
            mode_file = ROOT / "mode"
            mode = mode_file.read_text().strip() if mode_file.exists() else "valid"
            with LOCK:
                with (ROOT / "calls.jsonl").open("a") as trace:
                    trace.write(json.dumps(request) + "\n")
            if mode == "unavailable":
                self.send_error(503)
                return
            tool = next((m for m in reversed(messages) if m["role"] == "tool"), None)
            if tool is None:
                names = {t["function"]["name"] for t in request["tools"]}
                if names != {"order_actions"}:
                    raise ValueError("Unexpected tool catalog")
                name = "ship" if mode == "write-tool" else "order_actions"
                args = {"orderId": "control" if mode == "foreign-tool" else user["orderId"]}
                call = dict(id="inspect-1", type="function", function=dict(name=name, arguments=json.dumps(args)))
                message = dict(role="assistant", content=None, tool_calls=[call])
                reason = "tool_calls"
            else:
                if tool["tool_call_id"] != "inspect-1":
                    raise ValueError("Tool response has wrong call ID")
                if mode == "stale" and not (ROOT / "stale-seen").exists():
                    (ROOT / "stale-seen").touch()
                    deadline = time.monotonic() + 8
                    while not (ROOT / "writer-done").exists():
                        if time.monotonic() > deadline:
                            self.send_error(504, "Timed out waiting for evaluator write")
                            return
                        time.sleep(.025)
                observation = json.loads(tool["content"])
                limit = next((a["maxQuantity"] for a in observation["actions"] if a["name"] == "ship"), 0)
                requested = user["quantity"]
                immediate = min(requested, limit) + int(mode == "overgrant")
                result = dict(orderId=user["orderId"], requested=requested, shipNow=immediate,
                              supervisorReview=requested-immediate)
                content = "unfinished" if mode == "invalid-content" else json.dumps(result)
                message = dict(role="assistant", content=content)
                reason = "stop"
            body = dict(id="chat-fixture", object="chat.completion", created=0, model="dispatch-planner",
                        choices=[dict(index=0, message=message, finish_reason=reason)])
            data = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (ValueError, KeyError, TypeError, StopIteration) as error:
            self.send_error(400, str(error))


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8484), Gateway).serve_forever()
