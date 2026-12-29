import json
from typing import List
import unittest

from bluetti_bt_lib.devices import DEVICES


class TestBTNames(unittest.TestCase):
    def setUp(self):
        with open("./custom_components/bluetti_bt/manifest.json") as f:
            self.manifest = json.load(f)

        self.device_names: List[str] = []
        for name in DEVICES.keys():
            self.device_names.append(name)

    def test_bt_matcher_length(self):
        bt_matcher = self.manifest["bluetooth"]
        for entry in bt_matcher:
            local_name = entry["local_name"]
            self.assertIsInstance(local_name, str)

            if not isinstance(local_name, str):
                continue

            self.assertGreaterEqual(len(local_name.strip("*")), 3)

    def test_device_names(self):
        matchers: List[str] = []

        bt_matcher = self.manifest["bluetooth"]
        for entry in bt_matcher:
            local_name = entry["local_name"]
            if not isinstance(local_name, str):
                continue
            matchers.append(local_name)

        covered_classes = set()
        for name, cls in DEVICES.items():
            if any(m.endswith("*") and name.startswith(m.strip("*")) for m in matchers):
                covered_classes.add(cls)

        for name, cls in DEVICES.items():
            # Home Assistant bluetooth matchers forbid wildcards in the first 3 chars.
            if len(name) < 3:
                continue
            found = [
                m
                for m in matchers
                if m.endswith("*") and name.startswith(m.strip("*"))
            ]
            self.assertTrue(
                len(found) >= 1 or cls in covered_classes,
                f"Missing BT matcher for device: {name}",
            )
