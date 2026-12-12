"""Proof for the row 20 hotfix: the reservation registry gains exactly two scopes.

Two modes, standard library only.

1. Snapshot, run inside a janua-api image by the workflow (stdin of `python -`):

       docker run --rm -i --entrypoint python <env> IMAGE - < check_brand_scopes.py

   Imports the whole application and the registration check
   (`services/oauth_client_authority.py`, the enforcement point that reads the
   registry), then prints three lines:

   - DISCOVERY: the discovery document builds, and neither module it is built
     from names the registry. The workflow has proven every other file
     byte-identical, so discovery cannot differ. The document is never printed.
   - REGISTRY: every public frozenset of the registry (found generically, not
     from a list), every other public value, and a digest of each public
     function's source.
   - VERDICTS: what the functions the registration path calls
     (`is_reserved_scope`, `is_reserved_audience`, `is_reserved_name`,
     `reserved_fields`, `client_is_reserved`) answer for the two new scopes and for a
     fixed sample taken from `tests/unit/core/test_reserved_oauth_boundaries.py`.

   `--module-file PATH` snapshots a copy of the registry loaded from PATH
   instead (for a local run against `git show <ref>:<file>`); the application
   package must still be importable for `app.core.consent_purposes`.

2. Compare, run on the runner:

       python3 check_brand_scopes.py --compare BASE.txt NEW.txt

   Prints one PASS or FAIL line per property and exits 1 on any FAIL:

   (a) every set of the base is a subset of the same set in the new copy, and no
       set disappears or appears;
   (b) the only difference across all sets is that DHANAM_SCOPES, and every set
       that contained all of DHANAM_SCOPES on the base (the unions built from it),
       gain exactly `dhanam-brands:propose` and `dhanam-brands:read`; every other public value,
       every public name and every public function's source are unchanged;
   (c) the registration path's functions say "reserved" for both scopes on the
       new copy and "not reserved" on the base, and give identical answers for
       the fixed sample.
"""

from __future__ import annotations

import hashlib
import importlib.util
import inspect
import json
import re
import sys
from collections.abc import Mapping
from types import ModuleType, SimpleNamespace

TARGETS = ("dhanam-brands:propose", "dhanam-brands:read")
SOURCE_SET = "DHANAM_SCOPES"

# Fixed sample from tests/unit/core/test_reserved_oauth_boundaries.py: reserved
# and ordinary values, the Nauta neighbours and the scope's own look-alikes.
SAMPLE_SCOPES = [
    "crea-map:payment-mail",
    "white-label:branding",
    "connections:delegate",
    "madfam:silent_auth",
    "admin",
    "hcm:admin",
    "dhanam-cogs:read",
    "nauta-cogs:read",
    "nauta-labor-hours:read",
    "nauta-engagements:read",
    " nauta-labor-hours:read ",
    "phynd-crm-pipeline:read",
    "tlacuilo:extract",
    "yantra4d:render",
    "tulana:operator",
    "nauta:platform-admin",
    "openid",
    "offline_access",
    "hcm:hr",
    "selva:infer",
    "billing:read",
    "cogs:read",
    "nauta:labor-hours:read",
    "nauta.cogs:read",
    "nauta-plinth-alerts:publish-all",
    "nauta-plinth-alerts:read",
    "nauta-plinth-alerts:publish",
    "dhanam-cogs:read",
    "dhanam-bank-ledger:read",
    "dhanam-brands",
    "dhanam-brands:write",
    "dhanam-brands:read-all",
    "dhanam.brands:read",
    " dhanam-brands:read ",
]
SAMPLE_AUDIENCES = [
    "janua-email",
    "janua-anything-new",
    "karafiel-api",
    "nauta-api",
    "tlacuilo",
    "janua.dev",
    "nauta-portal",
    "symbiosis-hcm",
    "tenant-api",
]
SAMPLE_NAMES = [
    "madfam-portal",
    "selva-office-web",
    "creator-census",
    "tenant",
    "nauta-phynd-crm",
]


# -- snapshot (inside an image, or locally with --module-file) ----------------


def _load(module_file: str | None) -> ModuleType:
    if module_file is None:
        import app.main  # noqa: F401  the whole application imports
        import app.services.oauth_client_authority  # noqa: F401  the registration check
        from app.core import reserved_oauth_boundaries

        return reserved_oauth_boundaries
    spec = importlib.util.spec_from_file_location(
        "reserved_oauth_boundaries_under_check", module_file
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _encode(value):
    if isinstance(value, str):
        return {"kind": "str", "value": value}
    if isinstance(value, (tuple, list)):
        return {"kind": "seq", "items": [str(item) for item in value]}
    if isinstance(value, Mapping):
        # String values (the tenant-bound reasons) compare as text; any other
        # value (a consent purpose) by its type only, since its repr can hold a
        # set whose order changes between processes.
        return {
            "kind": "map",
            "items": sorted(
                [str(k), v if isinstance(v, str) else type(v).__name__]
                for k, v in value.items()
            ),
        }
    if isinstance(value, re.Pattern):
        return {"kind": "pattern", "value": value.pattern}
    return None


def _discovery() -> dict:
    from app.core import oauth_metadata, protected_resources

    return {
        "builds": "issuer" in oauth_metadata.authorization_server_metadata(),
        "names_the_module": any(
            "reserved_oauth_boundaries" in inspect.getsource(m)
            for m in (oauth_metadata, protected_resources)
        ),
    }


def _registry(module: ModuleType) -> dict:
    names = sorted(name for name in vars(module) if not name.startswith("_"))
    sets, others, functions = {}, {}, {}
    for name in names:
        value = getattr(module, name)
        if isinstance(value, (frozenset, set)):
            sets[name] = sorted(str(item) for item in value)
        elif inspect.isfunction(value) and value.__module__ == module.__name__:
            functions[name] = hashlib.sha256(
                inspect.getsource(value).encode()
            ).hexdigest()
        else:
            encoded = _encode(value)
            if encoded is not None:
                others[name] = encoded
    return {"names": names, "sets": sets, "others": others, "functions": functions}


def _verdicts(module: ModuleType) -> dict:
    def scope(s):
        return [module.is_reserved_scope(s), module.reserved_fields(scopes=[s])]

    def target(t):
        tenant_client = SimpleNamespace(
            name="tenant-publisher", audience=None, allowed_scopes=[t]
        )
        return {
            "is_reserved_scope": module.is_reserved_scope(t),
            "reserved_fields": module.reserved_fields(
                name="tenant-publisher",
                audience="tenant-api",
                scopes=["openid", t],
            ),
            "client_is_reserved": module.client_is_reserved(tenant_client),
        }

    return {
        "target": {t: target(t) for t in TARGETS},
        "sample": {
            "scopes": {s: scope(s) for s in SAMPLE_SCOPES},
            "audiences": {a: module.is_reserved_audience(a) for a in SAMPLE_AUDIENCES},
            "names": {n: module.is_reserved_name(n) for n in SAMPLE_NAMES},
        },
        "self_consistent": all(
            module.is_reserved_scope(s) for s in module.RESERVED_SCOPES
        )
        and all(module.is_reserved_audience(a) for a in module.RESERVED_AUDIENCES),
    }


def snapshot(module_file: str | None = None) -> str:
    module = _load(module_file)
    return "\n".join(
        [
            "DISCOVERY=" + json.dumps(_discovery(), sort_keys=True),
            "REGISTRY=" + json.dumps(_registry(module), sort_keys=True),
            "VERDICTS=" + json.dumps(_verdicts(module), sort_keys=True),
        ]
    )


# -- compare (on the runner) ---------------------------------------------------


def _parse(text: str) -> dict:
    found = {}
    for line in text.splitlines():
        key, sep, rest = line.partition("=")
        if sep and key in ("DISCOVERY", "REGISTRY", "VERDICTS"):
            found[key] = json.loads(rest)  # the last line of each kind wins
    missing = {"DISCOVERY", "REGISTRY", "VERDICTS"} - set(found)
    if missing:
        raise ValueError(f"snapshot lacks {sorted(missing)}")
    return found


def compare(base_text: str, new_text: str) -> list[tuple[bool, str]]:
    base, new = _parse(base_text), _parse(new_text)
    results: list[tuple[bool, str]] = []

    def check(ok: bool, message: str) -> None:
        results.append((bool(ok), message))

    expected_discovery = {"builds": True, "names_the_module": False}
    check(
        base["DISCOVERY"] == expected_discovery == new["DISCOVERY"],
        f"discovery builds on both and does not read the registry "
        f"(base {base['DISCOVERY']}, new {new['DISCOVERY']})",
    )

    b_reg, n_reg = base["REGISTRY"], new["REGISTRY"]
    b_sets = {k: set(v) for k, v in b_reg["sets"].items()}
    n_sets = {k: set(v) for k, v in n_reg["sets"].items()}

    # (a) nothing un-reserved; no set disappears or appears.
    gone = sorted(set(b_sets) - set(n_sets))
    check(not gone, f"(a) no set disappeared {gone or ''}".rstrip())
    appeared = sorted(set(n_sets) - set(b_sets))
    check(not appeared, f"(a) no set appeared {appeared or ''}".rstrip())
    lost = {
        k: sorted(b_sets[k] - n_sets[k])
        for k in b_sets
        if k in n_sets and b_sets[k] - n_sets[k]
    }
    check(
        not lost,
        f"(a) every base set is a subset of the new one ({len(b_sets)} sets){' LOST: ' + json.dumps(lost) if lost else ''}",
    )

    # (b) the only gains are TARGETS, in DHANAM_SCOPES and the sets built from it.
    check(
        SOURCE_SET in b_sets and SOURCE_SET in n_sets,
        f"(b) {SOURCE_SET} is a set on both",
    )
    gained = {
        k: sorted(n_sets[k] - b_sets[k])
        for k in b_sets
        if k in n_sets and n_sets[k] - b_sets[k]
    }
    derived = sorted(k for k in b_sets if b_sets[k] >= b_sets.get(SOURCE_SET, {None}))
    check(
        not (set(TARGETS) & set(b_sets.get(SOURCE_SET, set()))),
        f"(b) the base holds none of {list(TARGETS)} in {SOURCE_SET}",
    )
    check(
        sorted(gained) == derived and all(v == sorted(TARGETS) for v in gained.values()),
        f"(b) only {derived} changed, each gaining exactly {sorted(TARGETS)} (gained: {json.dumps(gained, sort_keys=True)})",
    )
    check(b_reg["names"] == n_reg["names"], "(b) public names unchanged")
    other_diff = sorted(
        k
        for k in set(b_reg["others"]) | set(n_reg["others"])
        if b_reg["others"].get(k) != n_reg["others"].get(k)
    )
    check(
        not other_diff,
        f"(b) every other public value unchanged ({len(b_reg['others'])} values){' CHANGED: ' + str(other_diff) if other_diff else ''}",
    )
    check(
        b_reg["functions"] == n_reg["functions"] and b_reg["functions"],
        f"(b) every public function's source unchanged ({sorted(b_reg['functions'])})",
    )

    # (c) the registration path's answers.
    b_v, n_v = base["VERDICTS"], new["VERDICTS"]
    for t in TARGETS:
        check(
            b_v["target"].get(t)
            == {
                "client_is_reserved": False,
                "is_reserved_scope": False,
                "reserved_fields": [],
            },
            f"(c) base: {t} is not reserved {json.dumps(b_v['target'].get(t), sort_keys=True)}",
        )
        check(
            n_v["target"].get(t)
            == {
                "client_is_reserved": True,
                "is_reserved_scope": True,
                "reserved_fields": ["allowed_scopes"],
            },
            f"(c) new: {t} is reserved {json.dumps(n_v['target'].get(t), sort_keys=True)}",
        )
    sample_diff = sorted(
        f"{kind}:{key}"
        for kind in ("scopes", "audiences", "names")
        for key in set(b_v["sample"][kind]) | set(n_v["sample"][kind])
        if b_v["sample"][kind].get(key) != n_v["sample"][kind].get(key)
    )
    sample_size = sum(
        len(b_v["sample"][kind]) for kind in ("scopes", "audiences", "names")
    )
    check(
        not sample_diff,
        f"(c) identical answers for the {sample_size}-value sample{' DIFFER: ' + str(sample_diff) if sample_diff else ''}",
    )
    check(
        b_v["self_consistent"] and n_v["self_consistent"],
        "(c) the predicates agree with the reserved sets on both",
    )
    return results


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[1] == "--compare":
        if len(argv) != 4:
            print(
                "usage: check_brand_scopes.py --compare BASE.txt NEW.txt",
                file=sys.stderr,
            )
            return 2
        with open(argv[2]) as fh:
            base_text = fh.read()
        with open(argv[3]) as fh:
            new_text = fh.read()
        try:
            results = compare(base_text, new_text)
        except (ValueError, KeyError) as exc:
            print(f"FAIL unreadable snapshot: {exc}")
            print("::error::row 20 proof failed")
            return 1
        for ok, message in results:
            print(("PASS " if ok else "FAIL ") + message)
        if all(ok for ok, _ in results):
            print(f"RESULT: PASS, the registry is strictly tighter by exactly {sorted(TARGETS)}")
            return 0
        print("::error::row 20 proof failed")
        return 1
    if len(argv) == 3 and argv[1] == "--module-file":
        print(snapshot(argv[2]))
        return 0
    if len(argv) <= 1 or argv[1:] == ["-"]:
        print(snapshot())
        return 0
    print(
        "usage: check_brand_scopes.py [--module-file PATH | --compare BASE.txt NEW.txt]",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
