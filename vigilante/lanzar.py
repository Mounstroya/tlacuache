"""Arranque para systemd con `python3 -I`: solo agrega la carpeta del programa, nunca la actual."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from vigilante import principal  # noqa: E402

sys.exit(principal())
