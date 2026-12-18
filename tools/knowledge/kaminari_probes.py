"""Read-only source probes for the Kaminari knowledge layer.

Every probe reads local repository files or the local vault index and returns
aggregate values only. Nothing is written, nothing is uploaded and no network
call is made. Personal data is never copied into the knowledge store.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path


VERSION_RE = re.compile(r"^\s*(\d+\.\d+\.\d+)\s*$")
CHANGELOG_RE = re.compile(r"^##\s+(\d+\.\d+\.\d+)", re.MULTILINE)
COMMAND_RE = re.compile(r"#\[tauri::command\]")
FN_RE = re.compile(r"\bfn\s+([a-z0-9_]+)")
TEST_RE = re.compile(r"^\s*def\s+(test_[a-z0-9_]+)\s*\(", re.MULTILINE)


@dataclass
class ProbeResult:
    name: str
    status: str
    values: dict = field(default_factory=dict)
    sources: list[str] = field(default_factory=list)
    detail: str = ""
    elapsed_ms: int = 0

    def ok(self) -> bool:
        return self.status == "ok"

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "status": self.status,
            "values": self.values,
            "sources": self.sources,
            "detail": self.detail,
            "elapsed_ms": self.elapsed_ms,
        }


def _read_text(path: Path) -> str:
    data = path.read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    return data.decode("utf-8", errors="replace")


def probe_version(repo: Path) -> ProbeResult:
    """Read the single version source."""
    path = repo / "VERSION"
    if not path.is_file():
        return ProbeResult("version", "missing", sources=[str(path)], detail="VERSION not found")
    match = VERSION_RE.match(_read_text(path))
    if not match:
        return ProbeResult("version", "error", sources=[str(path)], detail="VERSION is not x.y.z")
    return ProbeResult(
        "version",
        "ok",
        values={"version": match.group(1)},
        sources=[str(path)],
        detail="read VERSION",
    )


def probe_changelog(repo: Path) -> ProbeResult:
    """Read the top version heading from CHANGELOG.md."""
    path = repo / "CHANGELOG.md"
    if not path.is_file():
        return ProbeResult("changelog", "missing", sources=[str(path)], detail="CHANGELOG.md not found")
    match = CHANGELOG_RE.search(_read_text(path))
    if not match:
        return ProbeResult(
            "changelog", "error", sources=[str(path)], detail="no version heading found"
        )
    return ProbeResult(
        "changelog",
        "ok",
        values={"version": match.group(1)},
        sources=[str(path)],
        detail="first version heading",
    )


def probe_migrations(repo: Path) -> ProbeResult:
    """List the checked-in SQL migrations."""
    root = repo / "src-tauri" / "migrations"
    if not root.is_dir():
        return ProbeResult("migrations", "missing", sources=[str(root)], detail="migration folder not found")
    files = sorted(path.name for path in root.glob("*.sql") if path.is_file())
    return ProbeResult(
        "migrations",
        "ok",
        values={"files": files, "count": len(files)},
        sources=[str(root)],
        detail="checked-in SQL migrations",
    )


def probe_docs(repo: Path) -> ProbeResult:
    """List the Markdown documents under docs."""
    root = repo / "docs"
    if not root.is_dir():
        return ProbeResult("docs", "missing", sources=[str(root)], detail="docs folder not found")
    files = sorted(path.name for path in root.glob("*.md") if path.is_file())
    return ProbeResult(
        "docs",
        "ok",
        values={"files": files, "count": len(files)},
        sources=[str(root)],
        detail="docs Markdown files",
    )


def probe_commands(repo: Path) -> ProbeResult:
    """Collect Tauri command function names from Rust source."""
    root = repo / "src-tauri" / "src"
    if not root.is_dir():
        return ProbeResult("commands", "missing", sources=[str(root)], detail="Rust source folder not found")
    names: set[str] = set()
    files = 0
    for path in sorted(root.rglob("*.rs")):
        if not path.is_file():
            continue
        files += 1
        text = _read_text(path)
        for match in COMMAND_RE.finditer(text):
            tail = text[match.end() : match.end() + 400]
            fn = FN_RE.search(tail)
            if fn:
                names.add(fn.group(1))
    return ProbeResult(
        "commands",
        "ok",
        values={"commands": sorted(names), "count": len(names)},
        sources=[str(root)],
        detail=f"scanned {files} Rust files for #[tauri::command]",
    )


def probe_vault(vault_root: Path, project_folder: str) -> ProbeResult:
    """Read the vault index, note count and hub row count for one project."""
    folder = vault_root / project_folder
    index_path = folder / "index.json"
    hub_path = folder / "00 Index.md"
    sources = [str(folder)]
    if not folder.is_dir():
        return ProbeResult("vault", "missing", sources=sources, detail="project folder not found")
    entries = 0
    if index_path.is_file():
        try:
            payload = json.loads(_read_text(index_path))
            if isinstance(payload, list):
                entries = len(payload)
        except ValueError:
            return ProbeResult(
                "vault", "error", sources=[str(index_path)], detail="index.json is not valid JSON"
            )
    notes = len([path for path in folder.glob("*.md") if path.is_file()])
    hub_rows = 0
    if hub_path.is_file():
        for line in _read_text(hub_path).splitlines():
            if line.lstrip().startswith("| [["):
                hub_rows += 1
    return ProbeResult(
        "vault",
        "ok",
        values={"index_entries": entries, "note_files": notes, "hub_rows": hub_rows},
        sources=sources,
        detail="vault index, note files and hub topic rows",
    )


def probe_knowledge_tests(repo: Path) -> ProbeResult:
    """Count the knowledge layer test functions."""
    path = repo / "tools" / "knowledge" / "test_kaminari_knowledge.py"
    if not path.is_file():
        return ProbeResult("knowledge_tests", "missing", sources=[str(path)], detail="test file not found")
    names = TEST_RE.findall(_read_text(path))
    return ProbeResult(
        "knowledge_tests",
        "ok",
        values={"tests": names, "count": len(names)},
        sources=[str(path)],
        detail="test functions in the knowledge layer test file",
    )


def probe_cargo_dependencies(repo: Path) -> ProbeResult:
    """Read dependency versions from Cargo.lock (cookie and serde_json)."""
    path = repo / "src-tauri" / "Cargo.lock"
    if not path.is_file():
        return ProbeResult("cargo", "missing", sources=[str(path)], detail="Cargo.lock not found")
    text = _read_text(path)
    values = {}
    for name in ("cookie", "serde_json"):
        match = re.search(r'name = "' + name + r'"\r?\nversion = "([^"]+)"', text)
        if match:
            values[name + ".version"] = match.group(1)
    if not values:
        return ProbeResult("cargo", "error", sources=[str(path)], detail="no tracked dependency found")
    values["count"] = len(values)
    return ProbeResult(
        "cargo",
        "ok",
        values=values,
        sources=[str(path)],
        detail="dependency versions from Cargo.lock",
    )


def collect_probes(repo: Path, vault_root: Path, project_folder: str) -> dict[str, ProbeResult]:
    """Run every probe. A missing source becomes an explicit missing result."""
    return {
        "version": probe_version(repo),
        "changelog": probe_changelog(repo),
        "migrations": probe_migrations(repo),
        "docs": probe_docs(repo),
        "commands": probe_commands(repo),
        "vault": probe_vault(vault_root, project_folder),
        "cargo": probe_cargo_dependencies(repo),
        "knowledge_tests": probe_knowledge_tests(repo),
    }


def measured_values(results: dict[str, ProbeResult]) -> dict[str, object]:
    """Flatten probe results into claim-key values used by the validator."""
    values: dict[str, object] = {}
    version = results.get("version")
    changelog = results.get("changelog")
    migrations = results.get("migrations")
    docs = results.get("docs")
    commands = results.get("commands")
    vault = results.get("vault")
    tests = results.get("knowledge_tests")
    cargo = results.get("cargo")
    if version and version.ok():
        values["version"] = version.values["version"]
    if changelog and changelog.ok():
        values["changelog.version"] = changelog.values["version"]
    if migrations and migrations.ok():
        values["migrations.count"] = migrations.values["count"]
        values["migration.file"] = migrations.values["files"]
    if docs and docs.ok():
        values["docs.count"] = docs.values["count"]
        values["doc.path"] = docs.values["files"]
    if commands and commands.ok():
        values["commands.count"] = commands.values["count"]
    if vault and vault.ok():
        values["vault.index_entries"] = vault.values["index_entries"]
        values["vault.note_files"] = vault.values["note_files"]
        values["vault.hub_rows"] = vault.values["hub_rows"]
    if tests and tests.ok():
        values["knowledge.tests"] = tests.values["count"]
    if cargo and cargo.ok():
        for key in ("cookie.version", "serde_json.version"):
            if key in cargo.values:
                values[key] = cargo.values[key]
    return values


def probe_report(results: dict[str, ProbeResult]) -> dict:
    return {
        "probes": {name: result.as_dict() for name, result in results.items()},
        "measured": measured_values(results),
    }


if __name__ == "__main__":
    import argparse
    import os

    parser = argparse.ArgumentParser(description="Run the Kaminari knowledge probes")
    parser.add_argument("--repo", default=str(Path(__file__).resolve().parents[2]))
    parser.add_argument(
        "--vault-root",
        default=os.environ.get("KAMINARI_VAULT_ROOT", "D:/Data/OBSD/OpenChamber/OpenChamber"),
    )
    parser.add_argument("--project-folder", default="Kaminari Project")
    options = parser.parse_args()
    started = time.perf_counter()
    report = probe_report(
        collect_probes(Path(options.repo), Path(options.vault_root), options.project_folder)
    )
    report["elapsed_ms"] = int((time.perf_counter() - started) * 1000)
    print(json.dumps(report, indent=2))
