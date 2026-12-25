"""Start the second isolated W3 customer with its own active credential and inbox."""

from http.server import ThreadingHTTPServer
from signed import SignedCustomer

if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8185), SignedCustomer).serve_forever()
