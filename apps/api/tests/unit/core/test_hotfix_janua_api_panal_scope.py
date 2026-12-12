"""The Panal publisher scope hotfix (row 17) stays one file wide.

deployment/hotfix/janua-api-panal-scope builds production's image (row 16) plus
janua#882: `nauta-plinth-alerts:publish` joins NAUTA_SCOPES, so registering or
editing a client that carries it is a platform-admin action. These tests keep
the Dockerfile and the workflow from widening, pin the one change to janua#882's
hunks against production's copy, run the proof script on the two copies, and
keep the exception record open until the owner decides.
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).parents[5]
HOTFIX = ROOT / "deployment/hotfix/janua-api-panal-scope"
ROW14 = ROOT / "deployment/hotfix/janua-api-edge-hardening"
ROW16 = ROOT / "deployment/hotfix/janua-api-expires-in"
WORKFLOW = yaml.safe_load((ROOT / ".github/workflows/hotfix-janua-api-panal-scope.yml").read_text())
ROW16_WORKFLOW = yaml.safe_load(
    (ROOT / ".github/workflows/hotfix-janua-api-expires-in.yml").read_text()
)
ENV = WORKFLOW["env"]
MODULE = "core/reserved_oauth_boundaries.py"
SCOPE = '"nauta-plinth-alerts:publish"'
ROW16_DIGEST = "sha256:a56710072741383901904b79d35ac08367e7afaf3e94337b5d86d9a21ac00337"


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout


def _recorded_digest(folder: Path) -> str | None:
    found = re.search(
        r"^\| Hotfix digest \| `(sha256:[0-9a-f]{64})`",
        (folder / "README.md").read_text(),
        re.M,
    )
    return found.group(1) if found else None


def _reaches_the_production_pin(digest: str, block: str) -> bool:
    """Whether `digest` is the production pin, or a later hotfix reached from it
    through the exception records (each names the digest it `Replaces`)."""
    successors: dict[str, str] = {}
    for readme in sorted((ROOT / "deployment/hotfix").glob("*/README.md")):
        text = readme.read_text()
        replaces = re.search(r"^\| Replaces \| `(sha256:[0-9a-f]{64})`", text, re.M)
        successor = re.search(r"^\| Hotfix digest \| `(sha256:[0-9a-f]{64})`", text, re.M)
        if replaces and successor:
            successors[replaces.group(1)] = successor.group(1)
    seen: set[str] = set()
    while digest not in block:
        if digest not in successors or digest in seen:
            return False
        seen.add(digest)
        digest = successors[digest]
    return True


def _check_script():
    spec = importlib.util.spec_from_file_location(
        "check_panal_scope", HOTFIX / "check_panal_scope.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_base_is_row_16():
    assert _recorded_digest(ROW16) == ROW16_DIGEST
    assert ENV["BASE_IMAGE"] == f"ghcr.io/madfam-org/janua-api@{ROW16_DIGEST}"
    assert ENV["BASE_SIGNER"].endswith(
        "/.github/workflows/hotfix-janua-api-expires-in.yml@refs/heads/main"
    )


def test_production_copy_of_the_module_is_previous():
    """Row 14 laid apps/api/app at PREVIOUS without keeping this module at an
    older copy, and rows 15 and 16 shipped other files."""
    assert ENV["PREVIOUS"] == ROW16_WORKFLOW["env"]["PREVIOUS"]
    kept = (ROW14 / "kept_files.txt").read_text().split()
    assert MODULE not in kept
    assert ROW16_WORKFLOW["env"]["MODULE"] != MODULE
    row15 = yaml.safe_load(
        (ROOT / ".github/workflows/hotfix-janua-api-roles-filter.yml").read_text()
    )
    assert row15["env"]["MODULE"] != MODULE
    assert "oauth_provider_shared" not in MODULE


def test_dockerfile_is_the_base_plus_the_one_module():
    lines = [
        line
        for line in (HOTFIX / "Dockerfile").read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert ENV["MODULE"] == MODULE
    assert ENV["DOCKERFILE"] == str((HOTFIX / "Dockerfile").relative_to(ROOT))
    assert ENV["HOTFIX_DIR"] == str(HOTFIX.relative_to(ROOT))
    assert lines == [
        f"FROM {ENV['BASE_IMAGE']}",
        f"COPY --chown=janua:python apps/api/app/{MODULE} /app/app/{MODULE}",
    ]


def test_the_change_is_janua_882_and_nothing_else():
    previous, source = ENV["PREVIOUS"], ENV["SOURCE"]
    path = f"apps/api/app/{MODULE}"
    assert source.startswith("cd7c54fa")
    # Only janua#882 touched the module between production's copy and SOURCE,
    # and its parent still had production's copy.
    assert _git("log", "--format=%H", f"{previous}..{source}", "--", path).split() == [source]
    assert _git("diff", f"{previous}", f"{source}^", "--", path) == ""
    assert _git("diff", previous, source, "--", path) == _git(
        "diff", f"{source}^", source, "--", path
    )
    before = _git("show", f"{previous}:{path}")
    after = _git("show", f"{source}:{path}")
    assert SCOPE not in before and after.count(SCOPE) == 1
    numstat = _git("diff", "--numstat", previous, source, "--", path).split()
    assert numstat[:2] == ["10", "6"]


def test_a_later_edit_of_the_module_cannot_ride_this_row():
    """A later edit of the module must come with a new row, not ride this one.

    Row 17 is built and pinned (its record names the digest), so main's module
    may move on, as janua#826's row did once janua#882 edited it. What must
    hold: the workflow still refuses to build when main's module is not
    SOURCE's (a re-run cannot ship the later edit under this record), and main
    still reserves everything SOURCE reserved.
    """
    assert _recorded_digest(HOTFIX), "row 17 must be built before main's module moves on"
    steps = "\n".join(
        step.get("run", "") for job in WORKFLOW["jobs"].values() for step in job["steps"]
    )
    assert 'git diff --quiet "$SOURCE" HEAD -- "apps/api/app/$MODULE"' in steps
    assert 'git show "$SOURCE:apps/api/app/$MODULE" | cmp - "apps/api/app/$MODULE"' in steps

    from app.core import reserved_oauth_boundaries as now

    shipped: dict = {}
    source = _git("show", f"{ENV['SOURCE']}:apps/api/app/{MODULE}")
    exec(compile(source, "reserved_oauth_boundaries@row17", "exec"), shipped)
    assert shipped["RESERVED_AUDIENCES"] <= now.RESERVED_AUDIENCES
    assert shipped["RESERVED_SCOPES"] <= now.RESERVED_SCOPES
    assert shipped["RESERVED_SCOPE_NAMESPACES"] <= now.RESERVED_SCOPE_NAMESPACES
    assert set(now.TENANT_BOUND_MACHINE_SCOPES) <= set(shipped["TENANT_BOUND_MACHINE_SCOPES"])
    for name in (
        "RESERVED_AUDIENCE_PREFIXES",
        "RESERVED_SCOPE_SUFFIXES",
        "FIRST_PARTY_NAME_PREFIXES",
    ):
        assert shipped[name] == getattr(now, name), name
    assert now.is_reserved_scope(SCOPE.strip('"'))


def test_workflow_is_manual_from_main_and_signs_last():
    assert set(WORKFLOW[True]) == {"workflow_dispatch"}  # `on:` parses as True
    assert WORKFLOW["permissions"] == ROW16_WORKFLOW["permissions"]
    steps = WORKFLOW["jobs"]["build"]["steps"]
    assert WORKFLOW["jobs"]["build"]["runs-on"] == ROW16_WORKFLOW["jobs"]["build"]["runs-on"]
    uses = [step["uses"] for step in steps if "uses" in step]
    assert uses == [s["uses"] for s in ROW16_WORKFLOW["jobs"]["build"]["steps"] if "uses" in s]
    names = [step.get("name") for step in steps]
    assert names[0] == "Refuse anything but main"
    order = [
        "Dockerfile is the base plus the one module",
        "The shipped module is SOURCE's, and SOURCE is production's copy plus janua#882",
        "Base image is row 16",
        "Build and push",
        "Hotfix differs from the base by the one module",
        "Discovery untouched; the registry gains exactly nauta-plinth-alerts:publish",
        "Sign image with cosign",
    ]
    assert [n for n in names if n in order] == order
    scripts = "\n".join(step.get("run", "") for step in steps)
    for forbidden in (
        "git push",
        "git commit",
        "k8s/overlays",
        "kubectl",
        "gh workflow run",
        "psql",
    ):
        assert forbidden not in scripts, forbidden
    proof = next(s for s in steps if s.get("name") == order[5])["run"]
    assert "--compare /tmp/hotfix/base-check.txt /tmp/hotfix/new-check.txt" in proof


def test_the_proof_passes_on_production_copy_against_the_source(tmp_path):
    """The script the workflow runs, on the two copies: production's (PREVIOUS)
    and the one this row ships (SOURCE)."""
    check = _check_script()
    path = f"apps/api/app/{MODULE}"
    snapshots = {}
    for side, ref in (("base", ENV["PREVIOUS"]), ("new", ENV["SOURCE"])):
        copy = tmp_path / f"{side}_reserved_oauth_boundaries.py"
        copy.write_text(_git("show", f"{ref}:{path}"))
        snapshots[side] = check.snapshot(str(copy))
    results = check.compare(snapshots["base"], snapshots["new"])
    assert all(ok for ok, _ in results), [msg for ok, msg in results if not ok]
    # Reversed, the same proof refuses: it would un-reserve the scope.
    reversed_results = check.compare(snapshots["new"], snapshots["base"])
    assert not all(ok for ok, _ in reversed_results)
    assert any(not ok and "subset" in msg for ok, msg in reversed_results)


def test_production_pin_is_untouched_by_this_folder():
    kustomization = (ROOT / "k8s/overlays/production/kustomization.yaml").read_text()
    block = re.search(r"name: ghcr\.io/madfam-org/janua-api\n(?:\s+\S.*\n){1,3}", kustomization)
    assert block
    expected = _recorded_digest(HOTFIX) or ROW16_DIGEST
    assert _reaches_the_production_pin(expected, block.group(0))


def test_exception_record_says_what_is_decided():
    readme = (HOTFIX / "README.md").read_text()
    approved = re.search(r"^\| Approved by \| (.+) \|$", readme, re.M)
    assert approved
    if _recorded_digest(HOTFIX) is None:
        # Not built yet: the record says the decision is open, or names the
        # owner's dated approval; it never claims a build.
        decision = approved.group(1)
        assert "pending" in decision.lower() or re.match(r"Owner, 20\d\d-\d\d-\d\d ", decision)
        assert re.search(r"^\| Built by \| none yet", readme, re.M)
    else:
        # Built: the record names the owner's dated approval and the run.
        assert re.match(r"Owner, 20\d\d-\d\d-\d\d ", approved.group(1))
        assert re.search(r"^\| Built by \| \[run \d+\]", readme, re.M)
