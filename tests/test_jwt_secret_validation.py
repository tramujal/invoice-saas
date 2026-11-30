"""JWT_SECRET_KEY fails closed.

An empty or whitespace-only JWT_SECRET_KEY is treated as unset. In
production that is a startup error; elsewhere the documented insecure
development default is used with a warning (so local development and this
test suite need no configuration).

The branch logic lives in app.security.resolve_jwt_secret and is tested
directly. The module-level wiring (the value is evaluated once, at import)
is tested end to end in a subprocess, because ENVIRONMENT and
JWT_SECRET_KEY are read when app.security is first imported, which this
process already did with its own test values (see tests/conftest.py).
"""

import os
import subprocess
import sys
import warnings
from pathlib import Path

import pytest

from app.security import _INSECURE_DEV_SECRET, resolve_jwt_secret

REPO_ROOT = Path(__file__).resolve().parent.parent

UNSET_LIKE = [None, "", " ", "   ", "\t", "\n", " \t\n "]


# --- direct, branch by branch ------------------------------------------------


@pytest.mark.parametrize("raw", UNSET_LIKE)
@pytest.mark.parametrize("environment", ["development", "test", "staging", ""])
def test_unset_empty_or_whitespace_uses_the_dev_default_with_a_warning_outside_production(raw, environment):
    with pytest.warns(UserWarning, match="JWT_SECRET_KEY"):
        assert resolve_jwt_secret(raw, environment) == _INSECURE_DEV_SECRET


@pytest.mark.parametrize("raw", UNSET_LIKE)
def test_unset_empty_or_whitespace_is_a_startup_error_in_production(raw):
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY must be set"):
        resolve_jwt_secret(raw, "production")


def test_the_development_default_is_refused_in_production():
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY must be set"):
        resolve_jwt_secret(_INSECURE_DEV_SECRET, "production")


def test_the_development_default_still_works_with_a_warning_outside_production():
    # Backward compatible: spelling the default out explicitly behaves as before.
    with pytest.warns(UserWarning, match="JWT_SECRET_KEY"):
        assert resolve_jwt_secret(_INSECURE_DEV_SECRET, "development") == _INSECURE_DEV_SECRET


@pytest.mark.parametrize("environment", ["development", "test", "production"])
def test_a_real_secret_is_accepted_everywhere_without_a_warning(environment):
    real = "x" * 48
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # any warning would fail the test
        assert resolve_jwt_secret(real, environment) == real


def test_a_real_secret_is_returned_unchanged_never_stripped():
    # Stripping would silently change the signing key of an existing
    # deployment and invalidate every token it has issued.
    padded = "  a-real-secret-with-padding  "
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert resolve_jwt_secret(padded, "production") == padded


def test_the_production_error_message_says_how_to_fix_it():
    with pytest.raises(RuntimeError) as exc:
        resolve_jwt_secret("", "production")
    message = str(exc.value)
    assert "ENVIRONMENT=production" in message
    assert "empty" in message
    assert "token_urlsafe" in message


# --- the real import path, in a fresh interpreter ----------------------------


def _import_security(environment: str | None, secret: str | None) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k not in ("ENVIRONMENT", "JWT_SECRET_KEY")}
    if environment is not None:
        env["ENVIRONMENT"] = environment
    if secret is not None:
        env["JWT_SECRET_KEY"] = secret
    code = (
        "import app.security as s;"
        "print('USING_DEV_DEFAULT' if s.JWT_SECRET_KEY == s._INSECURE_DEV_SECRET else 'USING_REAL_SECRET')"
    )
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.mark.parametrize("secret", ["", "   ", "\t"])
def test_importing_the_app_in_production_with_an_empty_secret_exits_with_a_clear_error(secret):
    result = _import_security("production", secret)
    assert result.returncode != 0
    assert "JWT_SECRET_KEY must be set" in result.stderr


def test_importing_the_app_in_production_without_a_secret_exits_with_a_clear_error():
    result = _import_security("production", None)
    assert result.returncode != 0
    assert "JWT_SECRET_KEY must be set" in result.stderr


def test_importing_the_app_in_production_with_a_valid_secret_succeeds():
    result = _import_security("production", "q" * 48)
    assert result.returncode == 0, result.stderr
    assert "USING_REAL_SECRET" in result.stdout


@pytest.mark.parametrize("secret", [None, "", "   "])
def test_importing_the_app_in_development_keeps_working_with_the_default_and_a_warning(secret):
    result = _import_security("development", secret)
    assert result.returncode == 0, result.stderr
    assert "USING_DEV_DEFAULT" in result.stdout
    assert "JWT_SECRET_KEY" in result.stderr  # the warning
