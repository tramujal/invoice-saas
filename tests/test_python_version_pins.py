"""The Python version is declared in several places; they must agree.

The code base once imported fine on Python 3.14 (lazy annotations) and not at
all on 3.12, the version the Dockerfile and CI use, and nobody noticed
because development happened on 3.14. Render's own default is also a newer
Python than 3.12. So the pins are kept in step by a test instead of by memory:

    .python-version           the single source for tooling and the newer CI jobs
    Dockerfile                FROM python:X.Y-slim
    .github/workflows/ci.yml  the backend job's literal python-version
    render.yaml               PYTHON_VERSION (a full x.y.z, as Render requires)

Only major.minor is compared; the patch level is allowed to differ.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _minor(version: str) -> str:
    match = re.match(r"^\s*(\d+)\.(\d+)", version)
    assert match, f"not a Python version: {version!r}"
    return f"{match.group(1)}.{match.group(2)}"


def _text(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def _python_version_file() -> str:
    return _minor(_text(".python-version"))


def test_dockerfile_uses_the_pinned_python():
    match = re.search(r"^FROM\s+python:(\S+)", _text("Dockerfile"), flags=re.MULTILINE)
    assert match, "Dockerfile has no 'FROM python:' line"
    assert _minor(match.group(1)) == _python_version_file()


def test_ci_backend_job_uses_the_pinned_python():
    versions = re.findall(r'^\s*python-version:\s*"?([\d.]+)"?\s*$', _text(".github/workflows/ci.yml"), flags=re.MULTILINE)
    assert versions, "ci.yml pins no literal python-version (it should, in the backend job)"
    assert {_minor(v) for v in versions} == {_python_version_file()}


def test_render_blueprint_pins_the_same_python_with_a_full_version():
    # An uncommented envVars entry: `- key: PYTHON_VERSION` then `value: "x.y.z"`.
    match = re.search(
        r'^\s{6}- key: PYTHON_VERSION\s*\n\s{8}value:\s*"?(\d+\.\d+\.\d+)"?\s*$',
        _text("render.yaml"),
        flags=re.MULTILINE,
    )
    assert match, 'render.yaml must set PYTHON_VERSION to a fully qualified "x.y.z" (Render requires a full version in this variable)'
    assert _minor(match.group(1)) == _python_version_file()


def test_python_version_file_is_a_single_plain_version():
    content = _text(".python-version").strip()
    assert re.fullmatch(r"\d+\.\d+(\.\d+)?", content), content
