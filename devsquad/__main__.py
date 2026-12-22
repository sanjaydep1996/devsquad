# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""`python -m devsquad` does the same as `devsquad`."""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
