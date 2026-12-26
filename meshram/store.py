import json
import os
import tempfile


class Store:
    """Tiny JSON file state with atomic writes (survives crashes mid-save)."""

    def __init__(self, path):
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            with open(path) as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}

    def save(self):
        with tempfile.NamedTemporaryFile(mode="w", dir=os.path.dirname(self.path), delete=False) as f:
            tmp = f.name
            json.dump(self.data, f, indent=1)
        os.replace(tmp, self.path)
