"""Offline source, import-isolation, and standalone wheel verification for bt-api-run-contracts."""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile


ROOT = Path(__file__).resolve().parents[1]


def _run(cmd: list[str], *, cwd: Path, env: dict[str, str]) -> None:
    result = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        sys.stderr.write(result.stdout)
        sys.stderr.write(result.stderr)
        raise SystemExit(result.returncode)


def _clean_source_copy(dest: Path) -> Path:
    src_copy = dest / "source"
    pkg_dst = src_copy / "src" / "bt_api_run_contracts"
    pkg_dst.mkdir(parents=True)
    shutil.copy2(ROOT / "pyproject.toml", src_copy / "pyproject.toml")
    shutil.copy2(ROOT / "README.md", src_copy / "README.md")
    pkg_src = ROOT / "src" / "bt_api_run_contracts"
    for item in sorted(pkg_src.iterdir()):
        if item.name == "__pycache__" or item.suffix in {".pyc", ".pyo"}:
            continue
        if item.is_file():
            shutil.copy2(item, pkg_dst / item.name)
    return src_copy


def _record_digest(data: bytes) -> str:
    digest = hashlib.sha256(data).digest()
    encoded = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return f"sha256={encoded}"


def _build_purelib_wheel_stdlib(src_copy: Path, wheel_dir: Path) -> Path:
    pyproject = tomllib.loads((src_copy / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject["project"]
    dist_name = project["name"].replace("-", "_")
    version = project["version"]
    requires_python = project["requires-python"]
    dependencies = project.get("dependencies", [])
    package_data_cfg = (
        pyproject.get("tool", {}).get("setuptools", {}).get("package-data", {})
    )
    allowed_data = set(package_data_cfg.get("bt_api_run_contracts", []))

    dist_info = f"{dist_name}-{version}.dist-info"
    wheel_path = wheel_dir / f"{dist_name}-{version}-py3-none-any.whl"

    entries: list[tuple[str, bytes]] = []
    pkg_dir = src_copy / "src" / "bt_api_run_contracts"
    for item in sorted(pkg_dir.iterdir()):
        if not item.is_file():
            continue
        if item.suffix == ".py" or item.name in allowed_data:
            entries.append((f"bt_api_run_contracts/{item.name}", item.read_bytes()))

    readme_text = (src_copy / project["readme"]).read_text(encoding="utf-8")
    metadata_lines = [
        "Metadata-Version: 2.1",
        f"Name: {project['name']}",
        f"Version: {version}",
        f"Summary: {project['description']}",
        f"Requires-Python: {requires_python}",
    ]
    for dep in dependencies:
        metadata_lines.append(f"Requires-Dist: {dep}")
    metadata_lines.append("Description-Content-Type: text/markdown")
    metadata_lines.append("")
    metadata_lines.append(readme_text)
    metadata_bytes = "\n".join(metadata_lines).encode("utf-8")

    wheel_bytes = (
        "Wheel-Version: 1.0\n"
        "Generator: bt-api-run-contracts-stdlib-builder\n"
        "Root-Is-Purelib: true\n"
        "Tag: py3-none-any\n"
    ).encode("utf-8")
    top_level_bytes = b"bt_api_run_contracts\n"

    entries.append((f"{dist_info}/METADATA", metadata_bytes))
    entries.append((f"{dist_info}/WHEEL", wheel_bytes))
    entries.append((f"{dist_info}/top_level.txt", top_level_bytes))

    record_lines = [
        f"{arcname},{_record_digest(payload)},{len(payload)}"
        for arcname, payload in entries
    ]
    record_lines.append(f"{dist_info}/RECORD,,")
    record_bytes = ("\n".join(record_lines) + "\n").encode("utf-8")
    entries.append((f"{dist_info}/RECORD", record_bytes))

    with zipfile.ZipFile(wheel_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, payload in entries:
            zf.writestr(arcname, payload)
    return wheel_path


def main() -> None:
    base_env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONDONTWRITEBYTECODE="1")

    # 1. Run source test suite.
    src_env = dict(base_env, PYTHONPATH=str(ROOT / "src"))
    _run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=ROOT, env=src_env)

    # 2. Build clean wheel and verify out-of-tree installation without conftest.py.
    with tempfile.TemporaryDirectory(prefix="bt_run_contracts_verify_") as tmp:
        tmp_root = Path(tmp)
        src_copy = _clean_source_copy(tmp_root)
        wheel_dir = tmp_root / "wheels"
        wheel_dir.mkdir()

        has_setuptools = (
            importlib.util.find_spec("setuptools") is not None
            and importlib.util.find_spec("setuptools.build_meta") is not None
        )
        has_wheel = importlib.util.find_spec("wheel") is not None
        builder_label = "setuptools.build_meta" if (has_setuptools and has_wheel) else "stdlib-pep427"
        if has_setuptools and has_wheel:
            build_code = (
                "import setuptools.build_meta as bm, sys; "
                "print(bm.build_wheel(sys.argv[1]))"
            )
            _run([sys.executable, "-c", build_code, str(wheel_dir)], cwd=src_copy, env=base_env)
        else:
            _build_purelib_wheel_stdlib(src_copy, wheel_dir)

        wheels = list(wheel_dir.glob("bt_api_run_contracts-*.whl"))
        if len(wheels) != 1:
            raise SystemExit(f"expected 1 wheel, found: {wheels}")
        wheel_path = wheels[0]
        digest = hashlib.sha256(wheel_path.read_bytes()).hexdigest()

        site_dir = tmp_root / "site"
        site_dir.mkdir()
        with zipfile.ZipFile(wheel_path) as archive:
            names = set(archive.namelist())
            if "bt_api_run_contracts/py.typed" not in names:
                raise SystemExit("py.typed missing from built wheel")
            if any(name.startswith(("tests/", "docs/")) or name == "conftest.py" for name in names):
                raise SystemExit(f"unexpected non-package files in wheel: {sorted(names)}")
            metadata_files = [name for name in names if name.endswith(".dist-info/METADATA")]
            if len(metadata_files) != 1:
                raise SystemExit(f"expected 1 METADATA file, found: {metadata_files}")
            metadata_text = archive.read(metadata_files[0]).decode("utf-8")
            if "Requires-Python: >=3.11" not in metadata_text:
                raise SystemExit("Requires-Python >=3.11 missing in wheel METADATA")
            requires_dist = [
                line for line in metadata_text.splitlines() if line.startswith("Requires-Dist:")
            ]
            if requires_dist != ["Requires-Dist: PyYAML>=6.0,<7"]:
                raise SystemExit(f"unexpected Requires-Dist in wheel METADATA: {requires_dist}")
            archive.extractall(site_dir)

        isolated_tests = tmp_root / "tests"
        shutil.copytree(
            ROOT / "tests",
            isolated_tests,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
        )

        wheel_env = dict(base_env)
        wheel_env["PYTHONPATH"] = str(site_dir)

        isolation_check = """
import importlib.abc
from pathlib import Path
import sys

expected_site = Path(sys.argv[1]).resolve()

class BlockExternalRuntime(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname in ('backtrader', 'bt_api_runtime') or fullname.startswith(('backtrader.', 'bt_api_runtime.')):
            raise AssertionError('forbidden runtime/framework import: ' + fullname)

sys.meta_path.insert(0, BlockExternalRuntime())
import bt_api_run_contracts as pkg
pkg_file = Path(pkg.__file__).resolve()
assert expected_site in pkg_file.parents, f'imported from {pkg_file}, expected under {expected_site}'
assert (pkg_file.parent / 'py.typed').is_file(), 'installed py.typed missing'
"""
        _run(
            [sys.executable, "-c", isolation_check, str(site_dir)],
            cwd=tmp_root,
            env=wheel_env,
        )
        _run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(isolated_tests)],
            cwd=tmp_root,
            env=wheel_env,
        )
        print(f"VERIFIED builder={builder_label} wheel={wheel_path.name} sha256={digest}")


if __name__ == "__main__":
    main()
