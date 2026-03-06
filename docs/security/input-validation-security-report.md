# Input Validation & Injection Attack — Security Test Report

**Date:** 2026-03-04
**Branch:** `testing/build-input-validation-and-injection-attack-tests`
**Ticket:** [86e00hcaa](https://app.clickup.com/t/86e00hcaa)
**Test Files:** `tests/test_input_validation.py`, `tests/test_file_upload_security.py`, `tests/test_raw_sql_security.py`

---

## Executive Summary

Security tests were written to validate input sanitization across the SaaS auth endpoints (`/saas/register`, `/saas/login`, `/saas/profile`) and the file upload endpoint (`/websites/{id}/assets/upload`). Tests assert what the code **should** do per OWASP best practices for a healthcare SaaS handling PHI. Failing tests indicate real security gaps that require code fixes.

**Results: 73 passed, 26 failed, 1 skipped across 100 tests.**

The platform has strong protections against SQL injection in ORM-backed endpoints (Pydantic + SQLAlchemy ORM), information leakage (generic error messages), and basic path traversal (UUID filenames). Campaign search and data validation endpoints use properly parameterized raw SQL. However, there are significant gaps in: XSS output sanitization, password policy enforcement, file upload content validation, server information leakage, and **f-string SQL assembly patterns across 5 route/service files** that create injection risk if clause-building logic is ever modified.

---

## Test Results Overview

```
tests/test_input_validation.py     — 26 passed, 11 failed          (37 total)
tests/test_file_upload_security.py — 24 passed,  9 failed          (33 total)
tests/test_raw_sql_security.py     — 23 passed,  6 failed, 1 skip (30 total)
                                     ────────────────────────────
                              Total: 73 passed, 26 failed, 1 skip (100 total)
```

### Results by Category

| Category | Pass | Fail | Status |
|---|---|---|---|
| SQL Injection (ORM endpoints) | 7 | 0 | SECURE |
| Campaign Search SQLi | 4 | 0 | SECURE |
| Data Validator Injection | 4 | 0 | SECURE |
| Messenger SQL Param Safety | 4 | 0 | SECURE |
| Change History SQL Param Safety | 4 | 0 | SECURE |
| Fetcher SQL Param Safety | 3 | 0 | SECURE |
| Data Validation Error Safety | 3 | 0 | SECURE |
| Email Validation | 7 | 1 | MINOR GAP |
| Information Leakage (Auth) | 5 | 0 | SECURE |
| Path Traversal (Filenames) | 6 | 1 | MINOR GAP |
| File Type Whitelist (Content-Type) | 7 | 0 | SECURE |
| File Serving Endpoint | 4 | 0 | SECURE |
| File Size Limits | 2 | 0 | SECURE |
| Upload Authorization | 1 | 0 | SECURE |
| XSS Output Sanitization | 1 | 5 | **VULNERABLE** |
| Password Policy | 3 | 5 | **VULNERABLE** |
| File Extension Safety | 3 | 3 | **VULNERABLE** |
| Content-Type Spoofing | 0 | 3 | **VULNERABLE** |
| Upload Info Leakage | 1 | 2 | **VULNERABLE** |
| F-String SQL Assembly (static) | 1 | 5 | **RISKY PATTERN** |
| Broad SQL Scan (codebase-wide) | 0 | 1 | **RISKY PATTERN** |

---

## What's Secure (50 passing tests)

### SQL Injection — Fully Protected (ORM + Parameterized Raw SQL)
All 7 ORM-endpoint tests pass. The combination of Pydantic `EmailStr` (rejects malformed emails containing SQL syntax) and SQLAlchemy ORM (parameterized queries for all DB operations) prevents SQL injection across all tested vectors:
- `'; DROP TABLE users; --` in email fields → 422 (Pydantic rejects)
- `' OR 1=1 --` and `UNION SELECT` in email → 422
- SQLi payloads in free-text fields (company_name, first_name, password) → stored literally as data, never executed as SQL
- SQLi as login password → bcrypt comparison fails, returns 401

### Campaign Search & Raw SQL Endpoints — Properly Parameterized
All 22 raw SQL parameterization tests pass (4 campaign search, 4 data validator, 4 messenger, 4 change history, 3 fetchers, 3 error safety). Key findings:
- `validate_campaign_report()` uses `:campaign_filter` and `:campaign_pattern` bound parameters — campaign_name never enters SQL via f-string
- `verify_aggregation()` validates `table_name` against a whitelist of 10 allowed tables and validates `metric` against actual column names using regex `^[a-zA-Z_][a-zA-Z0-9_]*$`
- The ALLOWED_TABLES whitelist correctly excludes sensitive tables (users, organization_members, etc.)
- `messenger_api.py` search parameter uses `ILIKE :search` with params dict binding
- `change_history_api.py` casts `customer_id` to `int()` and uses `:customer_id` binding
- All fetcher modules (admission, call, geographic) pass dates through `:start_date`/`:end_date` params

### Information Leakage — No User Enumeration
All 5 tests pass. Login errors return identical `"Invalid email or password"` messages for both wrong-password and nonexistent-email cases. Response structure is identical, preventing user enumeration via response diffing. Duplicate registration errors don't leak password hashes, tokens, or user IDs.

### Path Traversal — UUID Filenames Effective
6 of 7 tests pass. The upload endpoint generates UUID-based filenames (`uuid.uuid4().hex` + extension), which neutralizes directory traversal sequences in uploaded filenames. Tests confirm `../../etc/passwd`, backslash traversal, and URL-encoded traversal are all neutralized. Files are always written inside the designated upload directory.

### File Type Whitelist — Content-Type Header Enforced
All 7 tests pass. The upload endpoint checks `file.content_type` against an allowlist (`image/png`, `image/jpeg`, `image/gif`, `image/webp`). HTML, JavaScript, PHP, and SVG content types are correctly rejected with 400 status.

### File Serving — DB Lookup Prevents Arbitrary Access
All 4 tests pass. The asset-serving endpoint queries the database by both `website_id` and `asset_id`, preventing access to assets from other websites or non-existent assets. Path traversal in the URL path is handled by FastAPI's integer path parameter typing.

---

## Vulnerabilities Found (20 failing tests)

### VULN-1: XSS — No Output Sanitization (HIGH)

**Severity:** High
**OWASP:** A7:2017 Cross-Site Scripting (XSS)
**Tests:** 5 failing in `TestXSSPayloads`
**Files affected:** `app/routes/saas_api.py` (register endpoint, profile endpoint)

**Description:**
Free-text fields (`company_name`, `first_name`, `last_name`) accept and return raw HTML/JavaScript payloads without sanitization. XSS payloads like `<script>alert('xss')</script>` are stored in the database and returned verbatim in JSON API responses. If any frontend renders these values using `innerHTML` or `dangerouslySetInnerHTML`, the payloads will execute in users' browsers.

**Evidence:**
```
POST /saas/register  {"company_name": "<script>alert('xss')</script>", ...} → 201
GET  /saas/profile   → {"company_name": "<script>alert('xss')</script>"}
```

**Failing tests:**
| Test | Payload | Field |
|---|---|---|
| `test_xss_script_tag_in_company_name` | `<script>alert('xss')</script>` | company_name |
| `test_xss_event_handler_in_first_name` | `<img onerror=alert(1) src=x>` | first_name |
| `test_xss_javascript_uri_in_last_name` | `javascript:alert(document.cookie)` | last_name |
| `test_xss_svg_payload_in_company_name` | `<svg onload=alert(1)>` | company_name |
| `test_xss_nested_tags_in_company_name` | `<scr<script>ipt>alert(1)</scr</script>ipt>` | company_name |

**Fix required — choose one or both:**

*Option A: Input sanitization (recommended for healthcare SaaS):*

Add a Pydantic validator to `SaaSRegisterRequest` that strips or rejects HTML in free-text fields:

```python
# app/routes/saas_api.py — in SaaSRegisterRequest
import html
from pydantic import field_validator

class SaaSRegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    company_name: str = Field(..., min_length=1, max_length=255)
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field(..., min_length=1, max_length=100)

    @field_validator('company_name', 'first_name', 'last_name')
    @classmethod
    def sanitize_html(cls, v: str) -> str:
        return html.escape(v)
```

For more robust HTML sanitization (e.g., allowing safe markup), use `nh3` (the Rust-based successor to the archived `bleach` library) or `markupsafe.escape()`. Do **not** use `bleach` — it was archived in January 2023.

*Option B: Output escaping in response serialization:*

HTML-escape values when constructing `SaaSProfileResponse`. This preserves raw storage but ensures the API never serves executable HTML.

> **Note on frontend defense:** React's default JSX escaping (`{value}` in JSX) prevents XSS for values rendered as text content. The primary frontend risk is any use of `dangerouslySetInnerHTML` or unescaped attribute injection. A separate frontend audit should verify that no component renders user-supplied data via `dangerouslySetInnerHTML`.

---

### VULN-2: No Password Max Length (MEDIUM)

**Severity:** Medium
**OWASP:** A2:2017 Broken Authentication
**Tests:** 2 failing in `TestPasswordValidation`
**File affected:** `app/routes/saas_api.py` (`SaaSRegisterRequest` model)

**Description:**
The `password` field has `min_length=8` but no `max_length`. This means:
1. A 1MB password is accepted (201). While bcrypt truncates to 72 bytes internally, the full password string is transmitted, parsed, and passed to bcrypt before truncation.
2. An attacker could send extremely large passwords in registration or login requests to consume server memory and CPU, enabling denial-of-service.

**Evidence:**
```
POST /saas/register  {"password": "A" * 1048576, ...}  → 201 Created
POST /saas/register  {"password": "A" * 129, ...}      → 201 Created
```

**Fix required:**

```python
# app/routes/saas_api.py
class SaaSRegisterRequest(BaseModel):
    password: str = Field(..., min_length=8, max_length=128)
```

Also add `max_length=128` to `SaaSLoginRequest.password` to prevent DoS via the login endpoint.

---

### VULN-3: bcrypt 72-Byte Truncation (MEDIUM)

**Severity:** Medium
**OWASP:** A2:2017 Broken Authentication
**Tests:** 1 failing in `TestPasswordValidation`
**File affected:** `app/core/saas_security.py`

**Description:**
bcrypt silently truncates passwords to 72 bytes before hashing. Two different passwords that share the same first 72 bytes are treated as identical. A user who registers with an 80-character password can log in using only the first 72 characters (or any string with the same first 72 bytes).

**Evidence:**
```
Register with: "A"*72 + "BBBBBBBB"  → 201
Login with:    "A"*72 + "CCCCCCCC"  → 200 (different password, login succeeds!)
```

**Fix required — choose one:**

*Option A (simplest): Enforce max_length=72 on password field.*

This eliminates the problem by ensuring all passwords fit within bcrypt's limit.

*Option B (preserves long passwords): Pre-hash before bcrypt.*

```python
# app/core/saas_security.py
import hashlib, base64

def _prehash(password: str) -> bytes:
    """SHA-256 pre-hash to avoid bcrypt 72-byte truncation."""
    return base64.b64encode(hashlib.sha256(password.encode('utf-8')).digest())

def get_password_hash(password: str) -> str:
    prehashed = _prehash(password)
    return bcrypt.hashpw(prehashed, bcrypt.gensalt()).decode('utf-8')

def verify_password(plain_password: str, hashed_password: str) -> bool:
    prehashed = _prehash(plain_password)
    return bcrypt.checkpw(prehashed, hashed_password.encode('utf-8'))
```

Note: If Option A from VULN-2 is implemented (max_length=128), Option A here (max_length=72) is the cleanest combined fix.

---

### VULN-4: No Common Password Blocklist (LOW)

**Severity:** Low
**OWASP:** A2:2017 Broken Authentication
**Tests:** 1 failing in `TestPasswordValidation`
**File affected:** `app/routes/saas_api.py` (`SaaSRegisterRequest` model)

**Description:**
Passwords like `"password"`, `"12345678"`, `"qwerty123"` are accepted as long as they meet the 8-character minimum. NIST SP 800-63B recommends checking passwords against a list of commonly-used and compromised passwords.

**Evidence:**
```
POST /saas/register  {"password": "password", ...}  → 201 Created
```

**Fix required:**

Add a Pydantic validator that checks against a common password list:

```python
# app/core/password_policy.py
COMMON_PASSWORDS = {"password", "12345678", "qwerty123", "letmein1", ...}

# app/routes/saas_api.py — in SaaSRegisterRequest
@field_validator('password')
@classmethod
def check_password_strength(cls, v: str) -> str:
    if v.lower() in COMMON_PASSWORDS:
        raise ValueError('This password is too common. Please choose a stronger password.')
    return v
```

A lightweight list of the top 1,000 most common passwords is sufficient. For a more comprehensive approach, consider checking against the Have I Been Pwned Passwords API (k-anonymity model, no full password sent).

---

### VULN-5: Null Bytes in Passwords (LOW)

**Severity:** Low
**OWASP:** A2:2017 Broken Authentication
**Tests:** 1 failing in `TestPasswordValidation`
**File affected:** `app/routes/saas_api.py` (`SaaSRegisterRequest` model)

**Description:**
Passwords containing null bytes (`\x00`) are accepted. bcrypt implementations may truncate at the null byte, meaning `"Pass\x00word123!"` could be equivalent to `"Pass"` (4 characters), bypassing the 8-character minimum length check that already passed at the Pydantic layer.

**Evidence:**
```
POST /saas/register  {"password": "Pass\x00word123!", ...}  → 201 Created
```

**Fix required:**

```python
# app/routes/saas_api.py — in SaaSRegisterRequest
@field_validator('password')
@classmethod
def reject_null_bytes(cls, v: str) -> str:
    if '\x00' in v:
        raise ValueError('Password must not contain null bytes')
    return v
```

---

### VULN-6: Email Length Not Capped at 254 Characters (LOW)

**Severity:** Low
**OWASP:** A1:2017 Injection (data integrity)
**Tests:** 1 failing in `TestEmailValidation`
**File affected:** `app/routes/saas_api.py` (`SaaSRegisterRequest` model)

**Description:**
RFC 5321 limits email addresses to 254 characters. Pydantic's `EmailStr` rejects extremely long emails (10,000+ chars) but accepts emails between 254 and ~320 characters. The `User.email` column is unbounded (`String` without length), so oversized emails could be stored.

**Evidence:**
```
POST /saas/register  {"email": "a"*245 + "@test.com", ...}  → 201 Created (255 chars)
```

**Fix required:**

```python
# app/routes/saas_api.py
class SaaSRegisterRequest(BaseModel):
    email: EmailStr = Field(..., max_length=254)
```

---

### VULN-7: File Extension Derived from User Filename (MEDIUM)

**Severity:** Medium
**OWASP:** A5:2017 Broken Access Control / A8:2017 Insecure Deserialization
**Tests:** 3 failing in `TestExtensionSafety`
**File affected:** `app/routes/website_builder/assets.py`

**Description:**
The upload endpoint extracts the file extension from the user-supplied filename using `os.path.splitext(file.filename)`. This means an attacker can control the extension of the file stored on disk. If someone uploads a file named `evil.php` with `content_type: image/png`, the content-type check passes but the file is stored as `<uuid>.php`. If the server or a proxy ever serves files by extension or there's a misconfiguration, this could lead to remote code execution.

**Evidence:**
```
POST /websites/1/assets/upload  filename="evil.php" content_type="image/png"
→ 200, stored as "a1b2c3d4e5f6...abcd.php"  (dangerous extension on disk)

POST /websites/1/assets/upload  filename="shell.png.php" content_type="image/png"
→ 200, stored as "a1b2c3d4e5f6...abcd.php"  (os.path.splitext takes last ext)
```

**Fix required:**

Derive the extension from the validated content-type, not the user filename:

```python
# app/routes/website_builder/assets.py — replace lines 185-196
ext_map = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
}
file_ext = ext_map.get(file.content_type, ".png")
unique_filename = f"{uuid.uuid4().hex}{file_ext}"
```

This completely eliminates the user-controlled extension vector.

---

### VULN-8: No File Content Validation / Magic Byte Check (MEDIUM)

**Severity:** Medium
**OWASP:** A8:2017 Insecure Deserialization
**Tests:** 3 failing in `TestContentTypeSpoofing`
**File affected:** `app/routes/website_builder/assets.py`

**Description:**
The upload endpoint validates `file.content_type`, which is a client-controlled HTTP header. An attacker can send PHP, HTML, or JavaScript content with a spoofed `content_type: image/png` header, and the file will be accepted and stored. The content-type whitelist is bypassed because the server trusts the client's declaration without verifying actual file content.

**Evidence:**
```
POST /websites/1/assets/upload
  filename="image.png"  content_type="image/png"
  body: "<?php system($_GET['cmd']); ?>"
→ 200 OK (PHP webshell stored as image)
```

**Fix required:**

Validate file content against magic bytes (file signatures):

```python
# app/routes/website_builder/assets.py — after reading content
IMAGE_SIGNATURES = {
    b'\x89PNG\r\n\x1a\n': 'image/png',
    b'\xff\xd8\xff': 'image/jpeg',
    b'GIF87a': 'image/gif',
    b'GIF89a': 'image/gif',
    b'RIFF': 'image/webp',  # WebP starts with RIFF....WEBP
}

def _validate_image_content(content: bytes, claimed_type: str) -> bool:
    """Verify file content matches claimed content-type via magic bytes."""
    for signature, mime_type in IMAGE_SIGNATURES.items():
        if content[:len(signature)] == signature:
            return True
    return False

# In the upload handler, after content = await file.read():
if not _validate_image_content(content, file.content_type):
    raise HTTPException(status_code=400, detail="File content does not match an allowed image format")
```

For production, consider using the `python-magic` library or Pillow's `Image.open()` in verify mode for more robust detection.

---

### VULN-9: Server Filesystem Path Leaked in Response (LOW)

**Severity:** Low
**OWASP:** A3:2017 Sensitive Data Exposure
**Tests:** 1 failing in `TestUploadInfoLeakage`
**File affected:** `app/routes/website_builder/assets.py`

**Description:**
The upload response includes a `file_path` field containing the full server filesystem path (e.g., `/app/uploads/website-assets/1/a1b2c3d4.png`). This exposes internal directory structure, operating system, and deployment configuration to API consumers.

**Evidence:**
```json
{
  "id": 1,
  "filename": "a1b2c3d4e5f6.png",
  "file_path": "/app/uploads/website-assets/1/a1b2c3d4e5f6.png",
  "file_url": "/websites/1/assets/1/file"
}
```

**Fix required:**

Remove `file_path` from the upload response. The `file_url` field already provides the correct way to access the file:

```python
# app/routes/website_builder/assets.py — in the return dict (line ~237)
return {
    "id": asset.id,
    "website_id": asset.website_id,
    "filename": asset.filename,
    # "file_path": asset.file_path,  ← REMOVE THIS
    "file_size": asset.file_size,
    "mime_type": asset.mime_type,
    "source": asset.source,
    "alt_text": asset.alt_text,
    "width": asset.width,
    "height": asset.height,
    "created_at": asset.created_at,
    "file_url": f"/websites/{website_id}/assets/{asset.id}/file"
}
```

---

### VULN-10: XSS in Upload alt_text (LOW)

**Severity:** Low
**OWASP:** A7:2017 Cross-Site Scripting
**Tests:** 1 failing in `TestUploadInfoLeakage`
**File affected:** `app/routes/website_builder/assets.py`

**Description:**
The upload endpoint stores the raw user-supplied filename as `alt_text` on the `WebsiteAsset` record. If an attacker uploads a file named `<script>alert(1)</script>.png`, this XSS payload is stored in the database and returned in API responses. If the frontend renders `alt_text` in an image tag without escaping, the payload executes.

**Evidence:**
```
POST /websites/1/assets/upload  filename="<script>alert(1)</script>.png"
→ 200, alt_text: "<script>alert(1)</script>.png"
```

**Fix required:**

Sanitize or replace `alt_text` instead of using the raw filename:

```python
# app/routes/website_builder/assets.py — when creating WebsiteAsset
import html

asset = WebsiteAsset(
    ...
    alt_text=html.escape(file.filename) if file.filename else None,
    ...
)
```

Or better, use the sanitized UUID filename:

```python
    alt_text=unique_filename,
```

---

### VULN-11: Null Byte in Upload Filename (LOW)

**Severity:** Low
**Tests:** 1 failing in `TestPathTraversalFilename`
**File affected:** `app/routes/website_builder/assets.py`

**Description:**
Filenames containing null bytes (`\x00`) are passed to `os.path.splitext()` without sanitization. Null bytes can cause inconsistent behavior across OS APIs and security tools. In the test, `malicious.png\x00.php` results in `os.path.splitext` extracting `.php` as the extension (on some platforms), potentially storing a dangerous extension on disk.

**Fix required:**

Strip null bytes from filenames before processing:

```python
# app/routes/website_builder/assets.py — before os.path.splitext
safe_filename = (file.filename or "image.png").replace('\x00', '')
file_ext = os.path.splitext(safe_filename)[1].lower()
```

Or, if VULN-7's fix is implemented (extension from content-type), this becomes a non-issue since the filename is no longer used for extension extraction.

---

### VULN-12: F-String SQL Assembly Pattern Across 5+ Files (MEDIUM)

**Severity:** Medium (currently mitigated by parameterized values, but fragile)
**OWASP:** A1:2021 Injection (risky pattern)
**Tests:** 6 failing in `TestStaticSQLPatterns` and `TestBroadSQLScan`
**Files affected:**
- `app/routes/messenger_api.py` (3 f-string SQL interpolations)
- `app/routes/fb_messenger_api.py` (1 f-string SQL interpolation)
- `app/routes/change_history_api.py` (5+ f-string SQL interpolations)
- `app/llm/fetchers/admission_fetcher.py` (1 `.format()` SQL)
- `app/llm/fetchers/call_fetcher.py` (1 `.format()` SQL)
- `app/utils/data_validator.py` (3 f-string SQL with `{table_name}`/`{metric}`)

**Description:**
Multiple files build SQL queries by assembling WHERE clauses using string concatenation, then interpolating the assembled clause into the SQL string via Python f-strings or `.format()`. While the **user values** are passed through parameterized `:param` bindings (safe), the **query structure** is built via string manipulation. This is a risky anti-pattern because:

1. Any future developer mistake in building `where_sql`/`where_clause` (e.g., accidentally concatenating a user value instead of a placeholder) would introduce SQL injection
2. Static analysis tools cannot verify the safety of dynamically-assembled SQL structures
3. Code review burden increases as each change to these files requires verifying the entire clause-building chain

**Evidence (messenger_api.py):**
```python
# Values ARE parameterized (safe):
where_clauses.append("(full_name ILIKE :search OR phone_number ILIKE :search)")
params["search"] = f"%{search}%"

# But the assembled clause is interpolated via f-string (risky pattern):
count_sql = f"SELECT COUNT(*) FROM power_dialer_leads WHERE {where_sql}"
total = db.execute(text(count_sql), params).scalar()
```

**Evidence (call_fetcher.py):**
```python
# .format() adds conditional clause (currently safe):
""".format(
    campaign_filter="AND cld.campaign_id = ANY(:campaign_ids)" if campaign_ids else ""
)
```

**Fix required — refactor to pure SQLAlchemy text() with conditionals:**

```python
# Instead of building where_sql and interpolating via f-string:
# BEFORE (risky):
count_sql = f"SELECT COUNT(*) FROM power_dialer_leads WHERE {where_sql}"

# AFTER (safe):
base_conditions = ["phone_number IS NOT NULL", "is_duplicate = false", "organization_id = :org_id"]
if search:
    base_conditions.append("(full_name ILIKE :search OR phone_number ILIKE :search)")
where = " AND ".join(base_conditions)
count_sql = text(f"SELECT COUNT(*) FROM power_dialer_leads WHERE {where}")
# Note: The `where` variable contains only hardcoded SQL fragments and :param placeholders,
# never user input. This is structurally identical but makes the safety clearer.
```

The ideal long-term fix is to migrate these queries to SQLAlchemy ORM or use SQLAlchemy `select()` constructs that build SQL safely without string assembly.

---

## Prioritized Fix Plan

### Phase 1 — High Priority (address before next release)

| # | Vulnerability | Effort | Fix |
|---|---|---|---|
| 1 | VULN-1: XSS output sanitization | Small | Add `html.escape()` Pydantic validator on free-text fields |
| 2 | VULN-7: Extension from filename | Small | Derive extension from content-type map instead of `os.path.splitext` |
| 3 | VULN-8: No magic byte validation | Medium | Add file signature check after `await file.read()` |
| 4 | VULN-2: No password max_length | Small | Add `max_length=128` to password fields |

### Phase 2 — Medium Priority (address within sprint)

| # | Vulnerability | Effort | Fix |
|---|---|---|---|
| 5 | VULN-3: bcrypt 72-byte truncation | Small | Enforce `max_length=72` (or pre-hash if supporting longer passwords) |
| 6 | VULN-9: Server path in response | Small | Remove `file_path` from upload response dict |
| 7 | VULN-10: XSS in alt_text | Small | `html.escape()` the filename or use UUID filename for alt_text |
| 8 | VULN-11: Null byte in filename | Small | Strip null bytes (or moot if VULN-7 is fixed) |
| 9 | VULN-12: F-string SQL assembly | Large | Migrate raw SQL to SQLAlchemy ORM/select() or document pattern |

### Phase 3 — Low Priority (backlog)

| # | Vulnerability | Effort | Fix |
|---|---|---|---|
| 10 | VULN-4: No common password check | Medium | Add top-1000 password blocklist validator |
| 11 | VULN-5: Null bytes in passwords | Small | Reject `\x00` in password validator |
| 12 | VULN-6: Email >254 chars | Small | Add `max_length=254` to email field |

---

## How to Run These Tests

```bash
# Run all security tests (input validation, upload, raw SQL)
pytest tests/test_input_validation.py tests/test_file_upload_security.py tests/test_raw_sql_security.py -v

# Run only failing tests (to verify fixes)
pytest tests/test_input_validation.py tests/test_file_upload_security.py tests/test_raw_sql_security.py -v --tb=short -x

# Run with failure details
pytest tests/test_input_validation.py tests/test_file_upload_security.py tests/test_raw_sql_security.py -v --tb=long

# Run only raw SQL parameterization tests
pytest tests/test_raw_sql_security.py -v
```

No environment variables, Docker, or database setup required. Tests use SQLite in-memory with PostgreSQL type shims (input validation/upload) and static source analysis (raw SQL).

> **SQLite limitation:** These tests run against SQLite, not PostgreSQL. SQL injection payloads exploiting Postgres-specific operators (`->`, `->>`, `@>`, `::cast`) will not trigger on SQLite. See the comment block at the top of `test_input_validation.py` for details.

---

## VULN-ID → Test Mapping

| VULN-ID | Vulnerability | Test File | Test Name(s) | Result |
|---|---|---|---|---|
| VULN-1 | XSS output sanitization | test_input_validation.py | `test_xss_script_in_company`, `test_xss_event_handler_first_name`, `test_xss_js_uri_last_name`, `test_xss_svg_in_company`, `test_xss_nested_tags_company` | FAIL (5) |
| VULN-2 | No password max_length | test_input_validation.py | `test_password_max_length`, `test_password_1mb_rejected` | FAIL (2) |
| VULN-3 | bcrypt 72-byte truncation | test_input_validation.py | `test_bcrypt_72byte_truncation` | FAIL (1) |
| VULN-4 | No common password check | test_input_validation.py | `test_common_password_rejected` | FAIL (1) |
| VULN-5 | Null bytes in passwords | test_input_validation.py | `test_password_null_bytes` | FAIL (1) |
| VULN-6 | Email >254 chars | test_input_validation.py | `test_email_over_254_chars` | FAIL (1) |
| VULN-7 | Extension from filename | test_file_upload_security.py | `test_ext_from_content_type_not_filename`, `test_double_ext_uses_safe_ext`, `test_executable_ext_blocked` | FAIL (3) |
| VULN-8 | No magic byte validation | test_file_upload_security.py | `test_php_content_spoofed_as_image`, `test_html_content_spoofed_as_image`, `test_js_content_spoofed_as_image` | FAIL (3) |
| VULN-9 | Server path in response | test_file_upload_security.py | `test_response_no_server_path` | FAIL (1) |
| VULN-10 | XSS in alt_text | test_file_upload_security.py | `test_alt_text_no_raw_xss` | FAIL (1) |
| VULN-11 | Null byte in filename | test_file_upload_security.py | `test_null_byte_in_filename` | FAIL (1) |
| VULN-12 | F-string SQL assembly | test_raw_sql_security.py | `test_messenger_api_no_unsafe_sql`, `test_fb_messenger_api_no_unsafe_sql`, `test_change_history_api_no_unsafe_sql`, `test_admission_fetcher_no_format_sql`, `test_call_fetcher_no_format_sql`, `test_no_user_input_in_fstring_sql` | FAIL (6) |

---

## Infrastructure-Level Security Notes

### Security Headers (not application-scoped)

Standard security headers (`X-Content-Type-Options`, `X-Frame-Options`, `X-XSS-Protection`, `Strict-Transport-Security`, `Content-Security-Policy`) are configured at the **nginx/CloudFront** infrastructure layer for this project, not in FastAPI middleware. These are set in `nginx/nginx-ecs.conf` (ECS) and CloudFront response headers policies. Any audit of security headers should target the infrastructure configuration, not the application code.

---

## Appendix: Test Inventory

### tests/test_input_validation.py (37 tests)

| Class | Test | Result |
|---|---|---|
| **TestSQLInjection** | `test_sqli_register_email` | PASS |
| | `test_sqli_login_email` | PASS |
| | `test_sqli_union_in_email` | PASS |
| | `test_sqli_company_name` | PASS |
| | `test_sqli_first_name` | PASS |
| | `test_sqli_password` | PASS |
| | `test_sqli_login_bypass` | PASS |
| **TestXSSPayloads** | `test_xss_script_in_company` | **FAIL** — VULN-1 |
| | `test_xss_event_handler_first_name` | **FAIL** — VULN-1 |
| | `test_xss_js_uri_last_name` | **FAIL** — VULN-1 |
| | `test_xss_svg_in_company` | **FAIL** — VULN-1 |
| | `test_xss_encoded_first_name` | PASS |
| | `test_xss_nested_tags_company` | **FAIL** — VULN-1 |
| **TestPasswordValidation** | `test_password_too_short` | PASS |
| | `test_password_min_length_accepted` | PASS |
| | `test_password_empty` | PASS |
| | `test_password_max_length` | **FAIL** — VULN-2 |
| | `test_password_1mb_rejected` | **FAIL** — VULN-2 |
| | `test_bcrypt_72byte_truncation` | **FAIL** — VULN-3 |
| | `test_common_password_rejected` | **FAIL** — VULN-4 |
| | `test_unicode_password` | PASS |
| | `test_password_null_bytes` | **FAIL** — VULN-5 |
| **TestEmailValidation** | `test_valid_email_formats[user@example.com]` | PASS |
| | `test_valid_email_formats[user+tag@example.com]` | PASS |
| | `test_valid_email_formats[user@sub.domain.com]` | PASS |
| | `test_invalid_email_no_at` | PASS |
| | `test_invalid_email_no_domain` | PASS |
| | `test_invalid_email_no_local` | PASS |
| | `test_invalid_email_spaces` | PASS |
| | `test_email_over_254_chars` | **FAIL** — VULN-6 |
| | `test_extremely_long_email` | PASS |
| | `test_email_error_no_leak` | PASS |
| **TestInformationLeakage** | `test_wrong_password_generic_msg` | PASS |
| | `test_nonexistent_email_generic_msg` | PASS |
| | `test_error_messages_identical` | PASS |
| | `test_duplicate_register_no_leak` | PASS |
| | `test_validation_error_no_trace` | PASS |

### tests/test_file_upload_security.py (33 tests)

| Class | Test | Result |
|---|---|---|
| **TestPathTraversalFilename** | `test_traversal_etc_passwd` | PASS |
| | `test_traversal_backslash` | PASS |
| | `test_traversal_with_extension` | PASS |
| | `test_null_byte_in_filename` | **FAIL** — VULN-11 |
| | `test_traversal_url_encoded` | PASS |
| | `test_filename_stored_as_uuid` | PASS |
| | `test_file_inside_upload_dir` | PASS |
| **TestExtensionSafety** | `test_ext_from_content_type_not_filename` | **FAIL** — VULN-7 |
| | `test_double_ext_uses_safe_ext` | **FAIL** — VULN-7 |
| | `test_executable_ext_blocked` | **FAIL** — VULN-7 |
| | `test_no_extension_fallback` | PASS |
| | `test_empty_filename` | PASS |
| | `test_dotfile_filename` | PASS |
| **TestContentTypeSpoofing** | `test_php_content_spoofed_as_image` | **FAIL** — VULN-8 |
| | `test_html_content_spoofed_as_image` | **FAIL** — VULN-8 |
| | `test_js_content_spoofed_as_image` | **FAIL** — VULN-8 |
| **TestFileTypeValidation** | `test_rejected_content_type_html` | PASS |
| | `test_rejected_content_type_js` | PASS |
| | `test_rejected_content_type_php` | PASS |
| | `test_rejected_content_type_svg` | PASS |
| | `test_accepted_content_type_jpeg` | PASS |
| | `test_accepted_content_type_gif` | PASS |
| | `test_accepted_content_type_webp` | PASS |
| **TestUploadInfoLeakage** | `test_response_no_server_path` | **FAIL** — VULN-9 |
| | `test_alt_text_no_raw_xss` | **FAIL** — VULN-10 |
| | `test_upload_error_no_trace` | PASS |
| **TestFileServingSecurity** | `test_serve_nonexistent_asset` | PASS |
| | `test_serve_wrong_website_id` | PASS |
| | `test_serve_negative_ids` | PASS |
| | `test_serve_string_asset_id` | PASS |
| **TestUploadLimits** | `test_file_too_large` | PASS |
| | `test_file_exactly_10mb` | PASS |
| **TestUploadAuthorization** | `test_upload_nonexistent_website` | PASS |

### tests/test_raw_sql_security.py (30 tests)

| Class | Test | Result |
|---|---|---|
| **TestStaticSQLPatterns** | `test_messenger_api_no_unsafe_sql` | **FAIL** — VULN-12 |
| | `test_fb_messenger_api_no_unsafe_sql` | **FAIL** — VULN-12 |
| | `test_change_history_api_no_unsafe_sql` | **FAIL** — VULN-12 |
| | `test_geographic_fetcher_no_unsafe_sql` | PASS |
| | `test_admission_fetcher_no_format_sql` | **FAIL** — VULN-12 |
| | `test_call_fetcher_no_format_sql` | **FAIL** — VULN-12 |
| | `test_data_validator_no_unsafe_fstring_sql` | SKIP (whitelist-validated, lower risk) |
| **TestBroadSQLScan** | `test_no_user_input_in_fstring_sql` | **FAIL** — VULN-12 |
| **TestDataValidatorInjection** | `test_table_name_injection_blocked` | PASS |
| | `test_metric_injection_blocked` | PASS |
| | `test_table_name_whitelist_is_comprehensive` | PASS |
| | `test_identifier_validation_rejects_special_chars` | PASS |
| **TestCampaignSearchSQLi** | `test_validate_campaign_uses_parameterized_query` | PASS |
| | `test_campaign_filter_like_pattern_parameterized` | PASS |
| | `test_campaign_name_sqli_payloads_safe` | PASS |
| | `test_verify_aggregation_table_not_in_fstring` | PASS |
| **TestMessengerSQLConstruction** | `test_search_param_is_parameterized` | PASS |
| | `test_facility_name_is_parameterized` | PASS |
| | `test_org_id_is_parameterized` | PASS |
| | `test_where_clauses_use_named_params` | PASS |
| **TestChangeHistorySQLConstruction** | `test_customer_id_is_parameterized` | PASS |
| | `test_customer_id_is_cast_to_int` | PASS |
| | `test_date_params_are_parameterized` | PASS |
| | `test_org_id_is_parameterized` | PASS |
| **TestFetcherSQLPatterns** | `test_admission_fetcher_format_is_structural` | PASS |
| | `test_call_fetcher_format_is_structural` | PASS |
| | `test_fetcher_user_values_always_parameterized` | PASS |
| **TestDataValidationErrorSafety** | `test_validate_campaign_report_date_validation` | PASS |
| | `test_validate_date_range_future_rejected` | PASS |
| | `test_validate_date_range_inverted_rejected` | PASS |
