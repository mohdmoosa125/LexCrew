import sys

from .cli import main

if __name__ == "__main__":          # the guard matters on Windows: the scan starts worker processes
    sys.exit(main() or 0)
