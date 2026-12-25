"""Read one fulfillment request from stdin and emit its reference reply on stdout."""

import json
import sys

from .protocol import OracleError, decode, python_reply


def main():
    """Return exit code 2 for invalid input without emitting a partial response."""
    try:
        reply = python_reply(decode(sys.stdin.buffer.read()))
    except OracleError as error:
        print(error, file=sys.stderr)
        return 2
    print(json.dumps(reply))
    return 0


if __name__ == "__main__":
    sys.exit(main())
