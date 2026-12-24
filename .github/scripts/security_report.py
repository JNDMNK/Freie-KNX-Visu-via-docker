"""Turns the scanner results of the weekly workflow into one Markdown report."""

import json
import os
import sys
from pathlib import Path
from typing import NamedTuple


class Finding(NamedTuple):
    source: str
    package: str
    installed: str
    fixed: str
    id: str
    severity: str


def from_pip(data: dict) -> set[Finding]:
    return {
        Finding(
            "Python",
            package["name"],
            package["version"],
            ", ".join(vuln["fix_versions"]) or "noch keine",
            vuln["id"],
            "unbekannt",
        )
        for package in data["dependencies"]
        for vuln in package.get("vulns", [])
    }


def from_npm(data: dict) -> set[Finding]:
    return {
        Finding(
            "npm",
            name,
            entry["range"],
            "verfügbar" if entry["fixAvailable"] else "noch keine",
            via["url"].rsplit("/", 1)[-1],
            via["severity"].upper(),
        )
        for name, entry in data["vulnerabilities"].items()
        for via in entry["via"]
        # Strings only point at another package that is listed itself.
        if isinstance(via, dict) and via["severity"] in {"high", "critical"}
    }


def from_trivy(data: dict) -> set[Finding]:
    if "ArtifactName" not in data:
        raise ValueError("not a Trivy report")
    return {
        Finding(
            "Image",
            vuln["PkgName"],
            vuln["InstalledVersion"],
            vuln.get("FixedVersion", "noch keine"),
            vuln["VulnerabilityID"],
            vuln["Severity"],
        )
        for result in data.get("Results") or []
        for vuln in result.get("Vulnerabilities") or []
    }


def render(findings: set[Finding], rebuild_helps: bool) -> str:
    lines = [
        "Die wöchentliche Prüfung hat Schwachstellen gefunden, für die Handlungsbedarf besteht.",
        "",
        "| Bereich | Paket | Installiert | Korrektur | Kennung | Schwere |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for finding in sorted(findings):
        cells = [f"`{str(cell).replace('|', '/').replace('`', '')}`" for cell in finding[1:5]]
        lines.append(f"| {finding.source} | {' | '.join(cells)} | {finding.severity} |")
    lines.append("")
    if rebuild_helps:
        lines.append(
            "Ein neuer Build behebt Funde im Image. Dafür gibt es einen eigenen Pull Request."
        )
    lines.append("Dieser Eintrag wird bei jeder Prüfung aktualisiert und schließt sich selbst.")
    return "\n".join(lines) + "\n"


def main(folder: Path) -> dict[str, bool]:
    def load(name: str) -> dict:
        return json.loads((folder / name).read_text(encoding="utf-8"))

    published = from_trivy(load("published.json"))
    rebuilt = from_trivy(load("rebuilt.json"))
    findings = from_pip(load("pip.json")) | from_npm(load("npm.json")) | published
    remaining = {(finding.package, finding.id) for finding in rebuilt}
    rebuild_helps = any((finding.package, finding.id) not in remaining for finding in published)
    (folder / "report.md").write_text(render(findings, rebuild_helps), encoding="utf-8")
    return {"findings": bool(findings), "rebuild_helps": rebuild_helps}


if __name__ == "__main__":
    outputs = main(Path(sys.argv[1]))
    text = "".join(f"{name}={str(value).lower()}\n" for name, value in outputs.items())
    print(text, end="")
    if "GITHUB_OUTPUT" in os.environ:
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            output.write(text)
