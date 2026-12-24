import json
import tempfile
import unittest
from pathlib import Path

import security_report


def trivy(*ids: str) -> dict:
    vulnerabilities = [
        {
            "PkgName": "openssl",
            "InstalledVersion": "1",
            "FixedVersion": "2",
            "VulnerabilityID": name,
            "Severity": "CRITICAL",
        }
        for name in ids
    ]
    return {"ArtifactName": "x", "Results": [{"Vulnerabilities": vulnerabilities}, {}]}


CLEAN = {
    "pip.json": {"dependencies": [{"name": "a", "version": "1", "vulns": []}]},
    "npm.json": {"vulnerabilities": {}},
    "published.json": trivy(),
    "rebuilt.json": trivy(),
}


class ReportTest(unittest.TestCase):
    def run_report(self, **changes: dict) -> tuple[dict[str, bool], str]:
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            files = CLEAN | {f"{key}.json": value for key, value in changes.items()}
            for file, content in files.items():
                (folder / file).write_text(json.dumps(content))
            return security_report.main(folder), (folder / "report.md").read_text()

    def test_clean(self) -> None:
        outputs, _ = self.run_report()
        self.assertEqual(outputs, {"findings": False, "rebuild_helps": False})

    def test_rebuild_fixes_image(self) -> None:
        outputs, text = self.run_report(published=trivy("CVE-1", "CVE-2"), rebuilt=trivy("CVE-2"))
        self.assertEqual(outputs, {"findings": True, "rebuild_helps": True})
        self.assertIn("CVE-1", text)

    def test_rebuild_does_not_help(self) -> None:
        outputs, _ = self.run_report(published=trivy("CVE-1"), rebuilt=trivy("CVE-1"))
        self.assertEqual(outputs, {"findings": True, "rebuild_helps": False})

    def test_npm_reports_only_serious_direct_advisories(self) -> None:
        def entry(*via: object) -> dict:
            return {"range": "<2", "fixAvailable": True, "via": list(via)}

        advisory = {"url": "https://github.com/advisories/GHSA-1", "severity": "high"}
        npm = {
            "vulnerabilities": {
                "@x/a": entry(advisory),
                "b": entry("@x/a"),
                "c": entry({**advisory, "severity": "low"}),
            }
        }
        outputs, text = self.run_report(npm=npm)
        self.assertTrue(outputs["findings"])
        self.assertIn("`@x/a`", text)
        self.assertNotIn("`c`", text)

    def test_broken_scan_is_an_error_not_a_clean_result(self) -> None:
        with self.assertRaises(ValueError):
            self.run_report(published={})
        with self.assertRaises(KeyError):
            self.run_report(npm={"error": "offline"})


if __name__ == "__main__":
    unittest.main()
