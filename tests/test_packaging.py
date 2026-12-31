# -*- coding: utf-8 -*-
"""Packaging, CI and documentation sanity checks (no Qt / no network)."""

import re
import unittest
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    try:
        import tomli as tomllib
    except ModuleNotFoundError:  # pragma: no cover - dev extra installs tomli
        tomllib = None

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = ROOT / "pyproject.toml"
CI_WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
README = ROOT / "README.md"
MANUAL = ROOT / "MANUAL.md"
REQUIREMENTS = ROOT / "requirements.txt"
GITIGNORE = ROOT / ".gitignore"


def load_pyproject():
    if tomllib is None:
        raise unittest.SkipTest("tomllib/tomli is not available")
    with PYPROJECT.open("rb") as handle:
        return tomllib.load(handle)


def read_config_version():
    """Read APP_VERSION without importing PyQt6-dependent modules."""
    text = (ROOT / "autoffmpeg" / "config.py").read_text(encoding="utf-8")
    match = re.search(r'^APP_VERSION\s*=\s*["\']([^"\']+)["\']', text,
                      re.MULTILINE)
    if not match:
        raise AssertionError("APP_VERSION not found in autoffmpeg/config.py")
    return match.group(1)


@unittest.skipIf(tomllib is None, "tomllib/tomli is not available")
class TestPyproject(unittest.TestCase):
    def setUp(self):
        self.data = load_pyproject()

    def test_build_backend_is_setuptools(self):
        build = self.data["build-system"]
        self.assertIn("setuptools", build["requires"][0])
        self.assertEqual(build["build-backend"], "setuptools.build_meta")

    def test_project_metadata(self):
        project = self.data["project"]
        self.assertEqual(project["name"], "autoffmpegui")
        self.assertEqual(project["version"], read_config_version())
        self.assertGreaterEqual(project["requires-python"], ">=3.10")
        self.assertEqual(project["readme"], "README.md")
        self.assertIn("PyQt6>=6.5", project["dependencies"])
        self.assertEqual(project["license"], {"text": "EUPL-1.2"})

    def test_package_discovery(self):
        self.assertIn("autoffmpeg", self.data["tool"]["setuptools"]["packages"])
        package_data = self.data["tool"]["setuptools"]["package-data"]
        self.assertIn("autoffmpeg", package_data)

    def test_console_scripts(self):
        scripts = self.data["project"]["scripts"]
        self.assertEqual(scripts["autoffmpeg"], "autoffmpeg.app:main")
        self.assertEqual(scripts["ffmpegx"], "autoffmpeg.app:main")
        app_source = (ROOT / "autoffmpeg" / "app.py").read_text(
            encoding="utf-8")
        self.assertRegex(app_source, r"(?m)^def main\(")

    def test_dev_extras(self):
        dev = self.data["project"]["optional-dependencies"]["dev"]
        joined = " ".join(dev)
        for tool in ("pytest", "ruff", "mypy", "pyright"):
            self.assertIn(tool, joined)

    def test_tool_configuration(self):
        ruff = self.data["tool"]["ruff"]
        self.assertIn(ruff["line-length"], (100, 120))
        self.assertEqual(ruff["target-version"], "py310")
        mypy = self.data["tool"]["mypy"]
        self.assertEqual(mypy["python_version"], "3.10")
        self.assertTrue(mypy["ignore_missing_imports"])


class TestCiWorkflow(unittest.TestCase):
    def setUp(self):
        self.text = CI_WORKFLOW.read_text(encoding="utf-8")

    def test_workflow_exists_and_parses(self):
        self.assertTrue(CI_WORKFLOW.is_file())
        self.assertGreater(len(self.text), 200)
        try:
            import yaml
        except ModuleNotFoundError:
            yaml = None
        if yaml is not None:
            data = yaml.safe_load(self.text)
            self.assertIsInstance(data, dict)
            self.assertIn("jobs", data)

    def test_triggers_matrix_and_offscreen(self):
        self.assertIn("push", self.text)
        self.assertIn("pull_request", self.text)
        self.assertIn("ubuntu-latest", self.text)
        self.assertIn("3.10", self.text)
        self.assertIn("3.12", self.text)
        self.assertIn("QT_QPA_PLATFORM", self.text)
        self.assertIn("offscreen", self.text)
        self.assertIn("unittest discover -s tests", self.text)
        self.assertIn("ruff check", self.text)
        self.assertIn("ffmpeg", self.text)
        self.assertIn("pip install -e", self.text)


class TestDocsAndRequirements(unittest.TestCase):
    def test_readme_and_manual_non_empty(self):
        for path in (README, MANUAL):
            text = path.read_text(encoding="utf-8")
            self.assertGreater(len(text.strip()), 500, path)
            self.assertIn("EUPL", text)
            self.assertIn("ffmpegx.py", text)

    def test_requirements_file(self):
        text = REQUIREMENTS.read_text(encoding="utf-8")
        self.assertIn("PyQt6", text)
        for line in text.splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                self.assertTrue(
                    stripped.startswith(("PyQt6", "ruff", "mypy", "pytest")),
                    stripped)

    def test_gitignore_ignores_build_artifacts(self):
        text = GITIGNORE.read_text(encoding="utf-8")
        for entry in ("dist/", "build/", "*.egg-info/", ".pytest_cache/",
                      ".mypy_cache/", ".ruff_cache/"):
            self.assertIn(entry, text)

    def test_italian_translation_catalog_present(self):
        ts = ROOT / "assets" / "i18n" / "autoffmpeg_it.ts"
        qm = ROOT / "assets" / "i18n" / "autoffmpeg_it.qm"
        self.assertTrue(ts.is_file(), ts)
        self.assertTrue(qm.is_file(), qm)
        self.assertGreater(qm.stat().st_size, 1000)
        ts_text = ts.read_text(encoding="utf-8")
        self.assertIn("<translation", ts_text)
        self.assertNotIn('type="unfinished"', ts_text)

    def test_docs_mention_architecture(self):
        arch = ROOT / "docs" / "ARCHITECTURE.md"
        self.assertTrue(arch.is_file())
        text = arch.read_text(encoding="utf-8")
        self.assertIn("core.py", text)
        self.assertIn("workers.py", text)
        self.assertIn("validation.py", text)


if __name__ == "__main__":
    unittest.main()
