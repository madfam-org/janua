"""Row 21 (registration limits) stays three files wide.

deployment/hotfix/janua-api-registration-limits ships production's image plus
three files from janua#913 and janua#914. These tests pin each shipped file to
production's copy plus only its merge's hunks.
"""

from __future__ import annotations

import hashlib
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).parents[5]
HOTFIX = ROOT / "deployment/hotfix/janua-api-registration-limits"
SOURCE_913 = "74b9e6cc8a57b2c70b2b938c4644413da335e1c5"
SOURCE_914 = "855d38edf6c249569cdf50a940e7811c66fffba0"
# Production's copies of the three files.
ROW19_SHIPPED = ROOT / "deployment/hotfix/janua-api-jwt-bearer/oauth_clients.py.shipped"
PREVIOUS_DEPENDENCIES = "6f57a21ecc11e503ba4138742efb9f27689b430c"  # janua#902 (row 19)
PREVIOUS_SCOPES = "b16869d75bf8e91967b3f8443032f01bc2463417"  # the base promotion
OAUTH_CLIENTS = "apps/api/app/routers/v1/oauth_clients.py"
SCOPES = "apps/api/app/routers/v1/internal_oauth_client_scopes.py"
DEPENDENCIES = "apps/api/app/dependencies.py"
SHIPPED = "deployment/hotfix/janua-api-registration-limits/oauth_clients.py.shipped"


def _git(*args: str, cwd: Path = ROOT, stdin: str | None = None) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, input=stdin, capture_output=True, text=True, check=True
    ).stdout


def test_the_merges_are_on_main_with_their_prs_subjects():
    for sha, number in ((SOURCE_913, 913), (SOURCE_914, 914)):
        _git("merge-base", "--is-ancestor", sha, "HEAD")
        assert _git("log", "-1", "--format=%s", sha).strip().endswith(f"(#{number})")


def test_each_merge_is_production_s_copy_plus_only_its_hunks():
    assert _git("diff", PREVIOUS_SCOPES, f"{SOURCE_914}^", "--", SCOPES) == ""
    assert (
        _git("diff", PREVIOUS_DEPENDENCIES, f"{SOURCE_913}^", "--", DEPENDENCIES) == ""
    )
    changed_913 = _git(
        "diff", "--name-only", f"{SOURCE_913}^", SOURCE_913, "--", "apps/api/app"
    )
    assert changed_913.split() == [DEPENDENCIES]
    changed_914 = _git(
        "diff", "--name-only", f"{SOURCE_914}^", SOURCE_914, "--", "apps/api/app"
    )
    assert sorted(changed_914.split()) == sorted([OAUTH_CLIENTS, SCOPES])
    numstat = _git(
        "diff", "--numstat", f"{SOURCE_914}^", SOURCE_914, "--", OAUTH_CLIENTS
    )
    assert numstat.split()[:2] == ["105", "2"]


def test_shipped_oauth_clients_is_row_19_s_copy_plus_janua_914():
    diff = _git("diff", f"{SOURCE_914}^", SOURCE_914, "--", OAUTH_CLIENTS)
    with tempfile.TemporaryDirectory() as work:
        target = Path(work) / "oauth_clients.py"
        target.write_bytes(ROW19_SHIPPED.read_bytes())
        # Outside a repository `git apply` patches plain files; -p6 strips
        # a/apps/api/app/routers/v1/.
        _git("apply", "-p6", "--unidiff-zero", "-", cwd=Path(work), stdin=diff)
        assert target.read_bytes() == (HOTFIX / "oauth_clients.py.shipped").read_bytes()


def test_files_sha256_holds_the_three_files_at_the_merges():
    entries = {}
    for line in (HOTFIX / "files.sha256").read_text().splitlines():
        digest, path = line.split(maxsplit=1)
        entries[path] = digest
    assert sorted(entries) == sorted([SHIPPED, SCOPES, DEPENDENCIES])
    expected = {
        SHIPPED: (ROOT / SHIPPED).read_bytes(),
        SCOPES: _git("show", f"{SOURCE_914}:{SCOPES}").encode(),
        DEPENDENCIES: _git("show", f"{SOURCE_913}:{DEPENDENCIES}").encode(),
    }
    for path, content in expected.items():
        assert entries[path] == hashlib.sha256(content).hexdigest(), path
