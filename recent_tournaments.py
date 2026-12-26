"""Small local recent-event list; stores tournament identifiers only."""

import json
from pathlib import Path
from current_event_client import path_identifier
from ai_workflow import write_outputs


def clean_keys(values):
    if not isinstance(values, list):
        return []
    keys = []
    for value in values:
        try:
            path_identifier(value)
        except ValueError:
            continue
        if value not in keys:
            keys.append(value)
    return keys[:10]


class RecentTournaments:
    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.keys = []
        if self.path:
            try:
                self.keys = clean_keys(json.loads(self.path.read_text()))
            except (OSError, ValueError):
                pass

    def remember(self, key):
        path_identifier(key)
        self.keys = clean_keys([key] + self.keys)
        if self.path:
            write_outputs(self.path.parent, {self.path.name: self.keys})
