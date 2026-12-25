"""The secret scanner must actually catch secrets (and stay quiet on a clean repo)."""

import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check-no-secrets.sh"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("git") is None, reason="needs bash and git"
)


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "scripts").mkdir()
    shutil.copy(SCRIPT, tmp_path / "scripts" / SCRIPT.name)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "app.py").write_text("print('hello')\n")
    (tmp_path / ".env.example").write_text("API_KEY=change-me\nSECRET=your-secret-here\n")
    return tmp_path


def scan(repo):
    return subprocess.run(
        ["bash", str(repo / "scripts" / SCRIPT.name)], cwd=repo, capture_output=True, text=True
    )


def test_clean_repo_passes(repo):
    result = scan(repo)
    assert result.returncode == 0, result.stdout
    assert "OK" in result.stdout


@pytest.mark.parametrize(
    "filename, content",
    [
        # Fixtures are split in two so that this file does not trip the scanner itself.
        ("config.py", "pass" 'word = "hunter2hunter2"\n'),
        ("settings.py", "API_" "KEY = 'abcd1234efgh5678'\n"),
        ("deploy.sh", "export TOKEN=gh" "p_" + "a" * 36 + "\n"),
        ("aws.txt", "AK" "IA" + "ABCDEFGHIJKLMNOP" + "\n"),
        ("key.txt", "-----BEGIN RSA " "PRIVATE KEY-----\nabc\n"),
    ],
)
def test_secret_patterns_are_caught(repo, filename, content):
    (repo / filename).write_text(content)
    result = scan(repo)
    assert result.returncode == 1 and "FAIL" in result.stdout


@pytest.mark.parametrize("name", [".env", ".env.local", "server.pem", "id_rsa", ".DS_Store"])
def test_forbidden_files_are_caught_even_if_empty(repo, name):
    (repo / name).write_text("")
    subprocess.run(["git", "add", "-f", name], cwd=repo, check=True)
    result = scan(repo)
    assert result.returncode == 1 and name in result.stdout


def test_env_example_with_placeholders_is_allowed(repo):
    (repo / ".env.example").write_text("JWT_SECRET=change-me\nDB_PASSWORD=\"change-me-please\"\n")
    assert scan(repo).returncode == 0
