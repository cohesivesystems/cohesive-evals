"""Start the second copy of the instrumented v1 provider in its own container."""

from observed_provider import run

if __name__ == "__main__":
    run(8182)
