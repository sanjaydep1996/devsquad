# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""The one work folder of these scripts: $SWARM_WORK, or work/ beside them. Run the scripts from inside it."""
import os, pathlib

WORK = pathlib.Path(os.environ.get("SWARM_WORK") or pathlib.Path(__file__).parent / "work").resolve()
