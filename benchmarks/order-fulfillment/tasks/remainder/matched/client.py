"""Disconnected loopback client. Time through response bytes, then check every ledger."""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import json
from threading import Barrier
from time import perf_counter_ns

WARM = 64
COUNT = 256
SIZE = WARM + COUNT
CELLS = (("cancel", 1), ("duplicate", 1), ("balance", 1), ("cancel", 8))


def exercise(kind, clients):
    """Warm each persistent connection on separate keys and synchronize timed starts."""
    offset = SIZE if clients > 1 else 0
    gate = Barrier(clients, timeout=30)
    read = kind == "balance"
    method = "GET" if read else "POST"
    route = "reservation-balance" if read else "cancel-remainder"

    def worker(index):
        """Issue a deterministic slice. Bad data, reconnects or timeouts invalidate the batch."""
        conn = HTTPConnection("127.0.0.1", 5088, timeout=10)
        times = []

        def request(n):
            """Time one HTTP request and complete response excluding client JSON decoding."""
            key = f"item{offset + n}"
            path = f"/orders/{key}/{route}"
            start = perf_counter_ns()
            conn.request(method, path)
            response = conn.getresponse()
            raw = response.read()
            end = perf_counter_ns()
            expected = dict(id=key, status="Cancelled", shipped=1, cancelled=2, outstanding=0)
            if response.status != 200 or json.loads(raw) != expected or response.will_close:
                raise ValueError((kind, key, response.status, raw[:300]))
            return end - start

        try:
            for n in range(index, WARM, clients):
                request(n)
            gate.wait()
            start = perf_counter_ns()
            for n in range(WARM + index, SIZE, clients):
                times.append(request(n))
            return start, perf_counter_ns(), times
        finally:
            conn.close()

    with ThreadPoolExecutor(clients) as pool:
        results = list(pool.map(worker, range(clients)))
    elapsed = max(end for _, end, _ in results) - min(start for start, _, _ in results)
    return dict(operation=kind, clients=clients, elapsedNs=elapsed,
                samplesNs=[sample for _, _, times in results for sample in times])


if __name__ == "__main__":
    print(json.dumps([exercise(*cell) for cell in CELLS]))
