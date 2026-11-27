"""Allow ``python -m monitorctl``."""

import sys

from monitorctl.cli import main

if __name__ == "__main__":
    sys.exit(main())
