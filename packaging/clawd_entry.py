"""Entry point for the frozen build (PyInstaller needs a script, not ``-m clawd_pet``)."""

import sys

from clawd_pet.app import main

sys.exit(main())
