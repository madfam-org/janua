"""The jwt-bearer hotfix (row 19) stays exactly as wide as it was reviewed.

deployment/hotfix/janua-api-jwt-bearer builds production's image (row 18) plus
janua#902, the RFC 7523 jwt-bearer grant: sixteen files, listed with their
digests in the folder's files.sha256. Ten of them modify a file production
already has; production's copy of each is the one at PREVIOUS (row 14's
source). Six of those are main's copies, and production's copy is the one
janua#902 changed, so they differ from production by janua#902's hunks alone.
Three (oauth_clients.py, oauth_provider_shared.py, oauth_client_service.py)
are main's copies plus janua#885 or janua#874, which production does not run,
so the image gets the folder's .shipped copies: production's copy plus only
janua#902's hunks (the .diff next to each). dependencies.py is janua#883's,
whose additive require_human_platform_admin janua#902 imports; without it the
image does not start. Migration 023 ships as a file; the schema change is the
operator SQL, applied by hand.

These tests keep the Dockerfile and the workflow from widening, prove each of
those claims from git, run the in-image proof's compare on synthetic
snapshots, and keep the exception record honest.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import re
import subprocess
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).parents[5]
HOTFIX = ROOT / "deployment/hotfix/janua-api-jwt-bearer"
ROW14 = ROOT / "deployment/hotfix/janua-api-edge-hardening"
ROW18 = ROOT / "deployment/hotfix/janua-api-depot-membership"
WORKFLOW = yaml.safe_load(
    (ROOT / ".github/workflows/hotfix-janua-api-jwt-bearer.yml").read_text()
)
ROW18_WORKFLOW = yaml.safe_load(
    (ROOT / ".github/workflows/hotfix-janua-api-depot-membership.yml").read_text()
)
ENV = WORKFLOW["env"]
ROW18_DIGEST = "sha256:81187bcccd25d83606bf34f485d472726f8924f3b0fd704c417f0829af744e41"
APP = "apps/api/app/"
MIGRATION = "apps/api/alembic/versions/023_oauth_client_jwt_bearer.py"

#: Shipped from main whole; production's copy is the one janua#902 changed.
IN_PLACE = [
    "core/oauth_metadata.py",
    "core/redis_circuit_breaker.py",
    "main_routers.py",
    "routers/v1/oauth_provider_token.py",
    "schemas/oauth_client.py",
    "services/oauth_client_authority.py",
]
#: Production's copy plus only janua#902's hunks: folder copy name -> image path.
FOLDER_COPIES = {
    "oauth_clients": "routers/v1/oauth_clients.py",
    "oauth_provider_shared": "routers/v1/oauth_provider_shared.py",
    "oauth_client_service": "services/oauth_client_service.py",
}
NEW = [
    "core/reserved_oauth_grants.py",
    "models/oauth_client_jwt_bearer.py",
    "routers/v1/oauth_client_jwt_bearer.py",
    "routers/v1/oauth_provider_jwt_bearer.py",
    "services/jwt_bearer_grant.py",
]
#: oauth_client_service.py: janua#902 edits a line janua#885 wrote (the public
#: client's secret), which production does not have. Production's line gets the
#: same rule (a jwt-bearer client never sees its placeholder secret), and the
#: create signature says the secret may be None (janua#885's line, verbatim).
ADAPTED = {
    "oauth_client_service": {
        "902_removed": [
            "        return client, plain_secret if client.is_confidential else None"
        ],
        "902_added": [
            "        return client, plain_secret if client.is_confidential and not jwt_bearer else None"
        ],
        "row_removed": [
            "    ) -> Tuple[OAuthClient, str]:",
            "        return client, plain_secret",
        ],
        "row_added": [
            "    ) -> Tuple[OAuthClient, Optional[str]]:",
            "        return client, None if jwt_bearer else plain_secret",
        ],
    }
}


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout


def _git_ok(*args: str) -> bool:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True).returncode == 0


def _recorded_digest(folder: Path) -> str | None:
    found = re.search(
        r"^\| Hotfix digest \| `(sha256:[0-9a-f]{64})`",
        (folder / "README.md").read_text(),
        re.M,
    )
    return found.group(1) if found else None


def _built() -> bool:
    return _recorded_digest(HOTFIX) is not None


def _reaches_the_production_pin(digest: str, block: str) -> bool:
    """Whether `digest` is the production pin, or a later hotfix reached from it
    through the exception records (each names the digest it `Replaces`)."""
    successors: dict[str, str] = {}
    for readme in sorted((ROOT / "deployment/hotfix").glob("*/README.md")):
        text = readme.read_text()
        replaces = re.search(r"^\| Replaces \| `(sha256:[0-9a-f]{64})`", text, re.M)
        successor = re.search(
            r"^\| Hotfix digest \| `(sha256:[0-9a-f]{64})`", text, re.M
        )
        if replaces and successor:
            successors[replaces.group(1)] = successor.group(1)
    seen: set[str] = set()
    while digest not in block:
        if digest not in successors or digest in seen:
            return False
        seen.add(digest)
        digest = successors[digest]
    return True


def _manifest() -> dict[str, str]:
    rows = {}
    for line in (HOTFIX / "files.sha256").read_text().splitlines():
        digest, path = line.split("  ", 1)
        rows[path] = digest
    return rows


def _instructions(dockerfile: Path) -> list[str]:
    return [
        line
        for line in dockerfile.read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def _changed_lines(diff_text: str) -> tuple[list[str], list[str]]:
    removed, added = [], []
    for line in diff_text.splitlines():
        if line.startswith(("---", "+++")):
            continue
        if line.startswith("-"):
            removed.append(line[1:])
        elif line.startswith("+"):
            added.append(line[1:])
    return removed, added


def _check_script():
    spec = importlib.util.spec_from_file_location(
        "check_jwt_bearer", HOTFIX / "check_jwt_bearer.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_base_is_row_18():
    assert _recorded_digest(ROW18) == ROW18_DIGEST
    assert ENV["BASE_IMAGE"] == f"ghcr.io/madfam-org/janua-api@{ROW18_DIGEST}"
    assert ENV["BASE_SIGNER"].endswith(
        "/.github/workflows/hotfix-janua-api-depot-membership.yml@refs/heads/main"
    )


def test_dockerfile_is_the_base_plus_the_sixteen_files():
    lines = _instructions(HOTFIX / "Dockerfile")
    assert lines[0] == f"FROM {ENV['BASE_IMAGE']}"
    copies = lines[1:]
    assert len(copies) == 10 and all(
        c.startswith("COPY --chown=janua:python ") for c in copies
    )
    shipped: dict[str, str] = {}
    for copy in copies:
        *sources, target = copy.split()[2:]
        for source in sources:
            image_path = target + Path(source).name if target.endswith("/") else target
            shipped[source] = image_path
    expected = {APP + f: "/app/app/" + f for f in IN_PLACE + NEW + ["dependencies.py"]}
    expected.update(
        {
            f"{ENV['HOTFIX_DIR']}/{name}.py.shipped": "/app/app/" + path
            for name, path in FOLDER_COPIES.items()
        }
    )
    expected[MIGRATION] = "/app/alembic/versions/023_oauth_client_jwt_bearer.py"
    assert shipped == expected
    # Every shipped file, and nothing else, is in the content manifest.
    assert set(_manifest()) == set(expected)


def test_production_copies_of_the_modified_files_are_previous():
    """Row 14 laid apps/api/app at PREVIOUS and kept none of these at an older
    copy; rows 15 to 18 shipped other files, or oauth_provider_shared.py at
    PREVIOUS itself (row 15)."""
    assert ENV["PREVIOUS"].startswith("ae191e86")
    modified = IN_PLACE + list(FOLDER_COPIES.values()) + ["dependencies.py"]
    kept = (ROW14 / "kept_files.txt").read_text().split()
    assert not set(modified) & set(kept)
    later = {
        "janua-api-roles-filter": {"routers/v1/oauth_provider_shared.py"},
        "janua-api-expires-in": {"routers/v1/oauth_provider_grants.py"},
        "janua-api-panal-scope": {"core/reserved_oauth_boundaries.py"},
        "janua-api-depot-membership": {
            "routers/v1/oauth_provider.py",
            "routers/v1/oauth_provider_data_api.py",
        },
    }
    for folder, files in later.items():
        copied = set()
        for copy in _instructions(ROOT / "deployment/hotfix" / folder / "Dockerfile")[
            1:
        ]:
            *sources, _target = copy.split()[2:]
            copied |= {s.removeprefix(APP) for s in sources}
        assert copied == files, folder
    row15 = yaml.safe_load(
        (ROOT / ".github/workflows/hotfix-janua-api-roles-filter.yml").read_text()
    )
    assert row15["env"]["SOURCE"] == ENV["PREVIOUS"]
    assert set(modified) & set().union(*later.values()) == {
        "routers/v1/oauth_provider_shared.py"
    }


def test_in_place_files_are_the_copies_janua_902_changed():
    for f in IN_PLACE:
        assert _git("diff", ENV["PREVIOUS"], ENV["MAIN_BEFORE"], "--", APP + f) == "", f


def test_dependencies_is_production_plus_janua_883s_additive_lines():
    path = APP + "dependencies.py"
    source = ENV["CONVERGE_SOURCE"]
    assert _git("log", "-1", "--format=%s", source).strip().endswith("(#883)")
    assert _git("diff", ENV["PREVIOUS"], f"{source}^", "--", path) == ""
    assert _git("diff", source, ENV["MAIN_BEFORE"], "--", path) == ""
    assert _git("diff", "--numstat", ENV["PREVIOUS"], source, "--", path).split()[
        :2
    ] == ["27", "0"]
    added = _git("show", f"{source}:{path}")
    assert "async def require_human_platform_admin(" in added
    assert "human_only: bool = False," in added
    # janua#902 needs exactly this name from it.
    router = (ROOT / APP / "routers/v1/oauth_client_jwt_bearer.py").read_text()
    assert "from app.dependencies import require_human_platform_admin" in router


def test_new_files_do_not_exist_in_production():
    for f in NEW:
        assert not _git_ok("cat-file", "-e", f"{ENV['PREVIOUS']}:{APP}{f}"), f
    base_versions = _git(
        "ls-tree", "--name-only", ENV["PREVIOUS"], "apps/api/alembic/versions/"
    )
    assert "023_oauth_client_jwt_bearer.py" not in base_versions


def test_folder_copies_are_production_plus_the_reviewed_diff():
    """Computed with the same `git diff --no-index -U3` the workflow runs, bytes end to end."""
    for name, path in FOLDER_COPIES.items():
        base = subprocess.run(
            ["git", "show", f"{ENV['PREVIOUS']}:{APP}{path}"],
            cwd=ROOT,
            check=True,
            capture_output=True,
        ).stdout
        with tempfile.NamedTemporaryFile("wb", suffix=".py") as handle:
            handle.write(base)
            handle.flush()
            out = subprocess.run(
                [
                    "git",
                    "diff",
                    "--no-index",
                    "--no-color",
                    "-U3",
                    handle.name,
                    str(HOTFIX / f"{name}.py.shipped"),
                ],
                capture_output=True,
            ).stdout
        assert out[out.index(b"@@") :] == (HOTFIX / f"{name}.diff").read_bytes(), name
        compile(
            (HOTFIX / f"{name}.py.shipped").read_text(), f"{name}.py.shipped", "exec"
        )


def test_folder_diffs_carry_janua_902s_hunks_and_nothing_else():
    """The lines each .diff adds and removes are the lines janua#902 adds and
    removes in the same file (main's copy against MAIN_BEFORE), except the one
    documented adaptation in oauth_client_service.py. Read from the working
    tree, so it holds until the row is built (see the next test)."""
    if _built():
        return
    for name, path in FOLDER_COPIES.items():
        row_removed, row_added = _changed_lines((HOTFIX / f"{name}.diff").read_text())
        pr_removed, pr_added = _changed_lines(
            _git("diff", ENV["MAIN_BEFORE"], "--", APP + path)
        )
        adapted = ADAPTED.get(name)
        if adapted:
            for line in adapted["902_removed"]:
                pr_removed.remove(line)
            for line in adapted["902_added"]:
                pr_added.remove(line)
            for line in adapted["row_removed"]:
                row_removed.remove(line)
            for line in adapted["row_added"]:
                row_added.remove(line)
            # The signature line is janua#885's, verbatim on main.
            assert adapted["row_added"][0] in (ROOT / APP / path).read_text()
        assert sorted(row_removed) == sorted(pr_removed), name
        assert sorted(row_added) == sorted(pr_added), name


def test_the_working_tree_files_are_still_the_reviewed_ones():
    """Until the image is built, a later edit of a shipped file must come with
    a new review of this row, not ride it. After the build the digest is the
    record and main may move on."""
    if _built():
        return
    for path, digest in _manifest().items():
        assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == digest, path


def test_migration_023_is_additive_and_follows_022():
    module = ast.parse((ROOT / MIGRATION).read_text())
    values = {
        t.id: ast.literal_eval(node.value)
        for node in module.body
        if isinstance(node, ast.Assign)
        for t in node.targets
        if isinstance(t, ast.Name) and t.id in {"revision", "down_revision"}
    }
    assert values == {
        "revision": "023_oauth_client_jwt_bearer",
        "down_revision": "022_user_primary_organization",
    }
    upgrade = next(
        n for n in module.body if isinstance(n, ast.FunctionDef) and n.name == "upgrade"
    )
    ops = {
        node.func.attr
        for node in ast.walk(upgrade)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "op"
    }
    assert ops == {"get_bind", "create_table"}, ops
    sql = (ROOT / "docs/ops/sql/023_oauth_client_jwt_bearer.sql").read_text()
    statements = re.sub(r"--[^\n]*", "", sql).upper()
    # Nothing but the new table, its grant and the revision bump: no DROP,
    # ALTER, DELETE FROM, TRUNCATE or REVOKE (``ON DELETE`` in a foreign key is not a statement).
    for forbidden in ("DROP ", "ALTER ", "DELETE FROM", "TRUNCATE", "REVOKE "):
        assert forbidden not in statements, forbidden
    assert re.findall(r"^\s*UPDATE (\w+)", statements, re.M) == ["ALEMBIC_VERSION"]
    assert "CREATE TABLE IF NOT EXISTS OAUTH_CLIENT_JWT_BEARER_BINDINGS" in statements


def test_workflow_is_manual_from_main_and_signs_last():
    assert set(WORKFLOW[True]) == {"workflow_dispatch"}  # `on:` parses as True
    assert WORKFLOW["permissions"] == ROW18_WORKFLOW["permissions"]
    assert (
        WORKFLOW["jobs"]["build"]["runs-on"]
        == ROW18_WORKFLOW["jobs"]["build"]["runs-on"]
    )
    steps = WORKFLOW["jobs"]["build"]["steps"]
    names = [step.get("name") for step in steps]
    assert names[0] == "Refuse anything but main"
    order = [
        "Dockerfile is the base plus the row's ten layers",
        "The shipped files are janua#902's, against production's copies",
        "Base image is row 18",
        "Build and push",
        "Hotfix differs from the base by exactly the row's files",
        "Discovery gains exactly the grant; routes gain exactly the admin routes; a garbage assertion is refused untouched",
        "The grant's unit tests pass on the image's application code",
        "Sign image with cosign",
    ]
    assert [n for n in names if n in order] == order
    assert names.index("Sign image with cosign") == len(names) - 2  # then the summary
    scripts = "\n".join(step.get("run", "") for step in steps)
    for forbidden in (
        "git push",
        "git commit",
        "sed -i",
        "> k8s/",
        "kubectl",
        "gh workflow run",
        "psql",
        "alembic upgrade",
        "enclii ",
    ):
        assert forbidden not in scripts, forbidden
    proof = next(s for s in steps if s.get("name") == order[5])["run"]
    assert "--compare /tmp/hotfix/base-check.txt /tmp/hotfix/new-check.txt" in proof
    assert "--network none" in proof
    assert 'sha256sum --check --strict "$HOTFIX_DIR/files.sha256"' in scripts
    base_step = next(s for s in steps if s.get("name") == "Base image is row 18")["run"]
    assert (
        "k8s/overlays/production/kustomization.yaml" in base_step
    )  # read, never written


def test_the_proof_accepts_the_row_and_refuses_a_wider_one():
    check = _check_script()
    base = {
        "grants": ["authorization_code", "refresh_token", "client_credentials"],
        "discovery_rest": "d" * 64,
        "routes": [f"GET /api/v1/r{i}" for i in range(400)],
        "unknown_grant": {
            "status": 400,
            "detail": "invalid_request: client_id required",
            "touched": [],
        },
        "garbage_assertion": None,
        "missing_table": None,
    }
    new = dict(
        base,
        grants=base["grants"] + [check.JWT_BEARER],
        routes=sorted(base["routes"] + list(check.ADDED_ROUTES)),
        garbage_assertion={"status": 400, "detail": check.REFUSED, "touched": []},
        missing_table="refused:binding_unavailable",
    )
    results = check.compare(base, new)
    assert all(ok for ok, _ in results), [m for ok, m in results if not ok]
    widened = [
        dict(new, routes=new["routes"] + ["POST /api/v1/extra"]),
        dict(new, discovery_rest="e" * 64),
        dict(
            new,
            garbage_assertion={
                "status": 400,
                "detail": check.REFUSED,
                "touched": ["db.add"],
            },
        ),
        dict(new, missing_table="raised:ProgrammingError"),
        dict(new, unknown_grant={"status": 500, "detail": None, "touched": []}),
        dict(new, grants=new["grants"] + ["password"]),
    ]
    for candidate in widened:
        assert not all(ok for ok, _ in check.compare(base, candidate)), candidate


def test_production_pin_is_untouched_by_this_folder():
    kustomization = (ROOT / "k8s/overlays/production/kustomization.yaml").read_text()
    block = re.search(
        r"name: ghcr\.io/madfam-org/janua-api\n(?:\s+\S.*\n){1,3}", kustomization
    )
    assert block
    expected = _recorded_digest(HOTFIX) or ROW18_DIGEST
    assert _reaches_the_production_pin(expected, block.group(0))


def test_exception_record_says_what_is_decided():
    readme = (HOTFIX / "README.md").read_text()
    approved = re.search(r"^\| Approved by \| (.+) \|$", readme, re.M)
    assert approved and re.match(r"Owner, 2026-12-10 ", approved.group(1))
    assert "«Go with the hotfix row for janua#902»" in approved.group(1)
    if not _built():
        assert re.search(r"^\| Built by \| none yet", readme, re.M)
        assert re.search(r"^\| Hotfix digest \| none yet", readme, re.M)
    else:
        assert re.search(r"^\| Built by \| \[run \d+\]", readme, re.M)


def test_promotion_hold_is_untouched():
    guard = (ROOT / "scripts/staging/promotion_runtime_guard.py").read_text()
    assert "JANUA_STAGING_RUNTIME_NOT_QUALIFIED" in guard
    assert "return 1" in guard
