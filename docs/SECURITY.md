# Security review

**Date:** 2026-12-24 · **Version:** 0.5.2 · **Scope:** the local helper (`helper/`) and the Chrome extension (`extension/`). There is no website, login, database, payment or cloud component, so many of the 27 checks do not apply. The helper is a single-user program that listens on `127.0.0.1` only, which makes it a "home-network style" app: the rules that matter are CSRF, DNS rebinding, CORS and not being reachable from other machines.

| # | Check | Status | Notes |
|---|---|---|---|
| 1 | Authentication | N/A | Single-user, loopback-only. Compensated by checks 13, 16 and the Host check below. |
| 2 | Hide API keys | OK | The project has no keys or tokens. `gitleaks` scan of the committed files: see Verification. |
| 3 | Lock the database | N/A | No database. |
| 4 | Enforce HTTPS | N/A | Plain HTTP on `127.0.0.1` only (verified: `ss -ltn` shows `127.0.0.1:8765`, not `0.0.0.0`). |
| 6 | Server-side validation | OK | Upload size capped **while reading** (chunked uploads too); odd-length audio rejected; `lang` and `task` are allowlists; `ctx` truncated; `partial`/`save` parsed as integers. Tests in `helper/test_helper.py`. |
| 7 | XSS | OK | Extension builds the DOM with `textContent`; no `innerHTML`, `eval` or `document.write` anywhere (grep). |
| 8 | Log suspicious activity | Fixed | One JSON line per refusal (`bad_host`, `missing_header`, `too_large`) with no audio, text or keys. Goes to stdout / journald. |
| 9 | Lock admin routes | N/A | No admin functions. |
| 10 | Parameterized queries | N/A | No SQL. |
| 11 | Env variables | OK | No secrets. Environment variables only tune behaviour (`TWITCHSUBS_IDLE_SECONDS`, etc.). Personal files (`helper/glossary.txt`, `samples/`, `models/`, `.venv/`) are git-ignored. |
| 12 | Rate limiting | Not needed | Loopback only and behind the Host and header checks; translations are serialised by a lock; request size is capped. A local process that already runs as the user could use the GPU, which is not a boundary this tool can defend. |
| 13 | Restrict CORS | OK | No `Access-Control-*` headers are ever sent (test `test_cors_not_allowed_for_web_pages` and `test_responses_carry_safe_headers_and_no_cors`). |
| 14 | Security headers | OK | API responses carry `X-Content-Type-Options: nosniff` and `Cache-Control: no-store`; the `Server` banner is off. No HTML is served by the helper. The extension uses Manifest V3's default CSP (no inline or remote scripts). |
| 15 | Secure cookies | N/A | No cookies. |
| 16 | CSRF protection | OK | Every request must carry the custom header `X-TwitchSubs: 1`, which forces a CORS preflight from any web page, and the helper never allows it. State changes (`/wake`, saving samples) need the same header. |
| 17 | Expiring reset links | N/A | No accounts. |
| 18 | Upload limits | OK | Audio only, max 20 s / 640 KB per request, read in a bounded way. Saved samples use generated file names (no user-controlled paths), a private (0700) folder and a 300 MB total cap. |
| 19 | Verify prices | N/A | No payments. |
| 20 | Debug mode off | OK | API docs and OpenAPI are disabled (probe: `/docs`, `/openapi.json` return 404); errors are generic; no reload mode. |
| 21 | Update dependencies | OK | `pip-audit -r requirements.txt`: no known vulnerabilities (2026-12-24). The extension has no npm dependencies. Versions are pinned in `requirements.txt`. |
| 22 | Remove unused packages | OK | Four direct Python dependencies plus the two NVIDIA runtime libraries; no npm packages. |
| 23 | Exposed files | OK | The helper serves no files. Probe: `/.env`, `/.git/config`, `/server.py`, `/package.json`, `/etc/passwd` all return 404. |
| 24 | Scan Git history | OK | `gitleaks git` run on the repository before pushing (see Verification). |
| 25 | Revoke leaked keys | N/A | No keys exist. |
| 26 | Full security review | See below | |
| 27 | Test + report | OK | This file; test counts below. |

## Found and fixed in this review
- **DNS rebinding (High for a local service).** The helper answered requests whatever host name they arrived with. A malicious web page could make its own host name resolve to `127.0.0.1`; the browser then treats the helper as part of that page, so the custom-header protection no longer blocks it, and the page could send audio (costing GPU time), wake the model, or trigger sample writing. Fixed: requests are refused with 403 unless the `Host` header is `127.0.0.1`, `localhost` or `[::1]`. Confirmed failing before and passing after; live probe with a spoofed `Host` returns 403 and is logged.
- **Unbounded chunked upload (Low).** The size limit was checked only after the whole body had been read, so a chunked upload with no `Content-Length` could use memory. Fixed: reading stops as soon as the limit is passed (test feeds an endless upload and requires a 413 within 10 chunks).
- No `nosniff` / `no-store` headers and a revealing `Server` banner. Fixed.

## Review notes (attacker's view)
- Another website: cannot call the helper (no CORS, custom header needed, Host checked).
- Another machine on the network: cannot connect (loopback only).
- Another user on the same computer: can reach `127.0.0.1:8765` (any local process can). The helper holds no secrets; the worst case is GPU use. Saved samples are in a 0700 folder.
- Malicious audio: parsed only as raw 16-bit samples by NumPy and Whisper; sizes are bounded.
- Supply chain: Python dependencies pinned and audited. The model is downloaded over HTTPS from Hugging Face; its checksum is **not** verified by the script (open item, low).

## Open items
- Model download is not checksum-verified (low). The file size is checked by the HTTP server only.
- The extension is loaded unpacked, so Chrome does not verify it against a store signature.
- A full legal and accessibility review (privacy page, WCAG audit) has **not** been done; it is only needed if this is ever published on the Chrome Web Store.

## Verification
- Helper tests: 62 passed (`.venv/bin/python -m pytest helper`). Extension logic tests: 26 passed (`node --test extension/`).
- New security tests were written first and seen failing against the old code, then passing after the fixes.
- Live probes against the running helper: spoofed `Host` (403), local host names (200), exposed-file probes (404), headers, listening address.
- Not verified: behaviour on Windows/macOS; the extension has no automated end-to-end test inside real Chrome (it was checked by hand on Linux).
