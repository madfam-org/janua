# Dependency Security Exceptions

Last reviewed: 2026-12-30 UTC

The Python dependency security gate is `pip-audit` in `.github/workflows/security.yml`. It remains blocking for every non-excepted advisory. The exceptions below are explicit because the current upstream advisories have no fixed release available, or are disputed upstream. Remove an exception as soon as a fixed release exists or the dependency can be replaced.

| Ecosystem | Package | Installed version | Advisory | CVE | Status | Required follow-up |
| --- | --- | ---: | --- | --- | --- | --- |
| Python | Pillow | 13.0.0 | GHSA-rr9w-vmjp-9cg9 | CVE-2026-137940 | No fixed release: 13.0.0 is the newest on 2026-12-22. The advisory is in the integer divide and modulo of `PIL.ImageMath`. Neither the API nor any installed dependency calls `ImageMath`; the API uses Pillow to resize avatars and to draw the MFA QR code. | Do not introduce `ImageMath`. Re-check on every weekly security scan; lock the fixed Pillow and remove the ignore as soon as one is released. |
| Python | bleach | 6.4.0 | GHSA-g75f-g53v-794x | None assigned | No fixed release: 6.4.0 is the newest on 2026-12-30, and the advisory covers 6.3.0 to 6.4.0. It is in `bleach.linkify(..., parse_email=True)`, whose email pattern takes seconds of CPU on a long text. The API calls only `bleach.clean` (`app/middleware/input_validation.py`), and no installed dependency requires bleach. | Do not introduce `linkify` with `parse_email`. Re-check on every weekly security scan; lock the fixed bleach and remove the ignore as soon as one is released. |

Local verification command:

```bash
cd apps/api
pip-audit -r requirements.txt \
  --ignore-vuln CVE-2026-137940 \
  --ignore-vuln GHSA-g75f-g53v-794x
```

Expected result on 2026-12-30:

```text
No known vulnerabilities found, 2 ignored
```

## Exceptions removed

Removed on 2026-12-22, because `pip-audit` reports no advisory against the locked versions and the ignores matched nothing:

| Package | Locked version | Advisory | CVE |
| --- | ---: | --- | --- |
| PyJWT | 2.15.1 | PYSEC-2025-183 | CVE-2025-45768 |
| Flask-Cors | 6.0.5 | PYSEC-2024-271 | CVE-2024-1681 |
| joblib | 1.6.0 | PYSEC-2024-277 | CVE-2024-34997 |

The cautions recorded with them still hold: keep the production CORS allowlists restricted, and do not load untrusted serialized joblib artifacts.
