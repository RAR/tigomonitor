"""Print the packages Home Assistant's own components need, as its manifests
pin them, for the installed Home Assistant: the test harness doesn't install
them, and the integration's dependency on bluetooth_adapters loads bluetooth
and usb. Read from the installed version, so they never drift from it.

    pip install $(python tests/ha_integration/component_requirements.py)
"""
import json
import sys
from pathlib import Path

import homeassistant.components as components

ROOT = Path(components.__path__[0])
seen, todo, reqs = set(), ["bluetooth_adapters"], []
while todo:
    name = todo.pop()
    if name in seen or not (ROOT / name / "manifest.json").is_file():
        continue
    seen.add(name)
    manifest = json.loads((ROOT / name / "manifest.json").read_text())
    reqs += manifest.get("requirements", [])
    todo += manifest.get("dependencies", [])
print(" ".join(sorted(set(reqs))))
sys.exit(0)
