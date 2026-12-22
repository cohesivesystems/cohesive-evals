"""Run the W1 receiver in a second container with its own ledger and listening port."""

from http.server import ThreadingHTTPServer
from receiver import Customer

if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8185), Customer).serve_forever()
