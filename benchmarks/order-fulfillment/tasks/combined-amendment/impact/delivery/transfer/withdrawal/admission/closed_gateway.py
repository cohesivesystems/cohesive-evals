"""Keep C5's independent provider and reject attempts before any stock mutation while closed."""

from gateway import Gateway, LOCK, Path, ThreadingHTTPServer, record


class AdmissionGateway(Gateway):
    """Record complete attempted requests separately from committed provider decisions."""

    def receive(self, key, data, **evidence):
        """Return a retryable refusal of transport while the evaluator holds the gate."""
        if Path("/tmp/closed").exists():
            with LOCK:
                record(action="deferred", operation=self.path, key=key, body=data)
            self.send_error(503)
            return
        super().receive(key, data, **evidence)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8588), AdmissionGateway).serve_forever()
