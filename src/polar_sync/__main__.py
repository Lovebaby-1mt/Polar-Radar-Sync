"""Allow `python -m polar_sync` to run."""
import sys

from polar_sync.main import main

sys.exit(main())
