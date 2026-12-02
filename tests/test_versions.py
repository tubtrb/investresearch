import json
from pathlib import Path
import unittest

from research.report import build
from research.tactical import RULE_VERSION

ROOT = Path(__file__).resolve().parents[1]


class VersionConsistency(unittest.TestCase):
    def test_version_matches_research_report_and_chart_packages(self):
        version = (ROOT / "VERSION").read_text().strip()
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")
        self.assertEqual(RULE_VERSION, version)
        self.assertIn(f"## v{version} ·", (ROOT / "CHANGELOG.md").read_text())
        chart = ROOT / "frontend/chart-engine"
        package = json.loads((chart / "package.json").read_text())
        lock = json.loads((chart / "package-lock.json").read_text())
        self.assertEqual(package["version"], version)
        self.assertEqual(lock["version"], version)
        self.assertEqual(lock["packages"][""]["version"], version)
        payload = json.loads((ROOT / "examples/staged-research.json").read_text())
        report = build({"research": payload})
        self.assertEqual(report["research_version"], version)
        self.assertEqual(report["schema_version"], 1)
