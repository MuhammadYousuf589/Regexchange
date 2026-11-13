"""``python -m regex_change``: run the command-line interface (FR-011)."""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
