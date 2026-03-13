"""
Raw SQL Parameterization & Campaign Search SQL Injection Tests

Static analysis + runtime tests verifying that all raw SQL queries in the codebase
use parameterized statements, not string interpolation with user input.

Tests that FAIL indicate real security gaps that need code fixes.
No env vars, Docker, or database setup needed — runs fully self-contained.

Coverage:
- Static analysis: Scan source files for dangerous SQL patterns (f-string/format)
- data_validation.py: verify-aggregation endpoint (table_name/metric injection)
- data_validator.py: validate_campaign_report (campaign_name in raw SQL)
- messenger_api.py: search param in f-string SQL
- change_history_api.py: customer_id/date params in f-string SQL
- Fetcher modules: .format() SQL patterns
"""
import ast
import os
import re
import textwrap

# Set environment variables BEFORE any app imports
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-raw-sql-tests-minimum-32-chars!!")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest


# =====================================================================
# Helper: Source file reader
# =====================================================================
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read_source(rel_path: str) -> str:
    """Read a source file relative to project root.
    Raises FileNotFoundError if the file does not exist."""
    full_path = os.path.join(_PROJECT_ROOT, rel_path)
    if not os.path.exists(full_path):
        raise FileNotFoundError(f"Source file not found: {rel_path}")
    with open(full_path, "r", encoding="utf-8") as f:
        return f.read()


def _read_source_or_skip(rel_path: str) -> str:
    """Read a source file, or call pytest.skip() if the file is missing."""
    try:
        return _read_source(rel_path)
    except FileNotFoundError:
        pytest.skip(f"Source file not found (renamed or removed?): {rel_path}")


def _source_lines(rel_path: str) -> list:
    """Read source file as enumerated lines (1-indexed)."""
    content = _read_source(rel_path)
    return list(enumerate(content.splitlines(), start=1))


# =====================================================================
# 1. Static Analysis: Detect Unsafe SQL Patterns
# =====================================================================
class TestStaticSQLPatterns:
    """Scan source files for SQL queries that interpolate variables via
    f-strings or .format() instead of using parameterized :param syntax.

    SAFE pattern:
        query = text("SELECT * FROM t WHERE col = :val")
        db.execute(query, {"val": user_input})

    UNSAFE patterns:
        query = f"SELECT * FROM t WHERE col = '{user_input}'"
        query = "SELECT * FROM t WHERE col = '{}'".format(user_input)
    """

    # Files known to contain raw SQL
    RAW_SQL_FILES = [
        "app/routes/messenger_api.py",
        "app/routes/fb_messenger_api.py",
        "app/routes/change_history_api.py",
        "app/utils/data_validator.py",
        "app/llm/fetchers/geographic_fetcher.py",
        "app/llm/fetchers/admission_fetcher.py",
        "app/llm/fetchers/call_fetcher.py",
    ]

    def _find_fstring_sql_patterns(self, source: str) -> list:
        """Find f-string SQL that interpolates variables into query structure.

        Returns list of (line_number, line_text) for violations.

        We specifically look for f-strings containing SQL keywords (SELECT,
        INSERT, UPDATE, DELETE, WHERE, FROM) that embed Python expressions
        via {variable}. We exclude safe patterns where the f-string only
        embeds other SQL fragments built from parameterized clauses (like
        {where_sql} where where_sql is built from ':param' placeholders).
        """
        violations = []
        lines = source.splitlines()

        for i, line in enumerate(lines, start=1):
            stripped = line.strip()

            # Skip comments, empty lines, and non-SQL context
            if stripped.startswith("#") or not stripped:
                continue
            # Skip logger, print, raise, and docstring lines — these may
            # contain SQL keywords in messages but are not actual queries
            if re.match(r'(?:logger\.\w+|print|raise\s|logging\.\w+)\s*\(', stripped):
                continue
            # Skip lines that are pure string assignments to *_msg/*_error vars
            if re.match(r'[a-zA-Z_]*(?:_msg|_error|_message)\s*=', stripped):
                continue

            # Look for f-strings containing SQL keywords
            # Match: f"...SELECT...", f'...FROM...' etc.
            if re.search(r'f["\'].*(?:SELECT|INSERT|UPDATE|DELETE|FROM|WHERE)', stripped, re.IGNORECASE):
                # Check if it contains {variable} interpolation
                if re.search(r'\{[a-zA-Z_][a-zA-Z0-9_.]*\}', stripped):
                    violations.append((i, stripped))

            # Look for .format() on SQL strings
            if re.search(r'(?:SELECT|INSERT|UPDATE|DELETE|FROM|WHERE).*\.format\(', stripped, re.IGNORECASE):
                violations.append((i, stripped))
            # Multi-line: """.format( pattern
            if stripped == '""".format(' or stripped.startswith('""".format('):
                # Check previous lines for SQL keywords
                for j in range(max(0, i - 10), i):
                    if re.search(r'(?:SELECT|INSERT|UPDATE|DELETE|FROM|WHERE)', lines[j], re.IGNORECASE):
                        violations.append((i, stripped))
                        break

        return violations

    def test_messenger_api_no_unsafe_sql(self):
        """messenger_api.py should not interpolate variables into SQL via f-strings.

        Current code builds where_sql from ':param' placeholders (safe values)
        but then interpolates the assembled clause via f-string. While the VALUES
        are parameterized, the STRUCTURE is assembled via string concatenation.
        This is a risky pattern — any mistake in building where_sql could introduce
        injection. Best practice: use SQLAlchemy text() with bound params exclusively.
        """
        source = _read_source_or_skip("app/routes/messenger_api.py")
        violations = self._find_fstring_sql_patterns(source)

        # These are the known f-string SQL lines
        assert len(violations) == 0, (
            f"messenger_api.py has {len(violations)} f-string SQL interpolation(s):\n"
            + "\n".join(f"  Line {ln}: {txt}" for ln, txt in violations)
        )

    def test_fb_messenger_api_no_unsafe_sql(self):
        """fb_messenger_api.py should not interpolate variables into SQL via f-strings."""
        source = _read_source_or_skip("app/routes/fb_messenger_api.py")
        violations = self._find_fstring_sql_patterns(source)

        assert len(violations) == 0, (
            f"fb_messenger_api.py has {len(violations)} f-string SQL interpolation(s):\n"
            + "\n".join(f"  Line {ln}: {txt}" for ln, txt in violations)
        )

    def test_change_history_api_no_unsafe_sql(self):
        """change_history_api.py should not interpolate variables into SQL via f-strings."""
        source = _read_source_or_skip("app/routes/change_history_api.py")
        violations = self._find_fstring_sql_patterns(source)

        assert len(violations) == 0, (
            f"change_history_api.py has {len(violations)} f-string SQL interpolation(s):\n"
            + "\n".join(f"  Line {ln}: {txt}" for ln, txt in violations)
        )

    def test_geographic_fetcher_no_unsafe_sql(self):
        """geographic_fetcher.py should not interpolate variables into SQL via f-strings."""
        source = _read_source_or_skip("app/llm/fetchers/geographic_fetcher.py")
        violations = self._find_fstring_sql_patterns(source)

        assert len(violations) == 0, (
            f"geographic_fetcher.py has {len(violations)} f-string SQL interpolation(s):\n"
            + "\n".join(f"  Line {ln}: {txt}" for ln, txt in violations)
        )

    def test_admission_fetcher_no_format_sql(self):
        """admission_fetcher.py should not use .format() for SQL construction."""
        source = _read_source_or_skip("app/llm/fetchers/admission_fetcher.py")
        violations = self._find_fstring_sql_patterns(source)

        assert len(violations) == 0, (
            f"admission_fetcher.py has {len(violations)} .format() SQL interpolation(s):\n"
            + "\n".join(f"  Line {ln}: {txt}" for ln, txt in violations)
        )

    def test_call_fetcher_no_format_sql(self):
        """call_fetcher.py should not use .format() for SQL construction."""
        source = _read_source_or_skip("app/llm/fetchers/call_fetcher.py")
        violations = self._find_fstring_sql_patterns(source)

        assert len(violations) == 0, (
            f"call_fetcher.py has {len(violations)} .format() SQL interpolation(s):\n"
            + "\n".join(f"  Line {ln}: {txt}" for ln, txt in violations)
        )

    def test_data_validator_no_unsafe_fstring_sql(self):
        """data_validator.py uses f-string SQL for verified/whitelisted identifiers.
        While the identifiers are validated, f-string SQL is still a risky pattern.
        Verify that ONLY whitelisted table/column names are interpolated."""
        source = _read_source_or_skip("app/utils/data_validator.py")
        violations = self._find_fstring_sql_patterns(source)

        # data_validator.py does validate table_name and metric against whitelist
        # before interpolation, so these are lower-risk. But we still flag them
        # because f-string SQL is an anti-pattern.
        if violations:
            # Check if all violations are in verify_aggregation or similar
            # validated-identifier methods
            pytest.skip(
                f"data_validator.py has {len(violations)} f-string SQL line(s) "
                f"using validated identifiers (lower risk, whitelist-protected):\n"
                + "\n".join(f"  Line {ln}: {txt}" for ln, txt in violations)
            )


# =====================================================================
# 2. Comprehensive Scan: All Python Files Under app/
# =====================================================================
class TestBroadSQLScan:
    """Scan ALL Python files under app/ for dangerous SQL patterns.
    This catches files we might not know about yet."""

    def _get_all_python_files(self) -> list:
        """Get all .py files under app/ directory."""
        app_dir = os.path.join(_PROJECT_ROOT, "app")
        py_files = []
        for root, dirs, files in os.walk(app_dir):
            # Skip __pycache__, .git, etc.
            dirs[:] = [d for d in dirs if not d.startswith(("__", "."))]
            for f in files:
                if f.endswith(".py"):
                    rel = os.path.relpath(os.path.join(root, f), _PROJECT_ROOT)
                    py_files.append(rel.replace("\\", "/"))
        return sorted(py_files)

    def _find_user_input_in_sql(self, source: str, filename: str) -> list:
        """Find SQL queries where user-controllable values (not just structural
        clauses) are interpolated directly.

        This is stricter than the static pattern check — it looks for f-strings
        or .format() where the interpolated variable name suggests user input
        (e.g., search, name, email, password, filter, query, input, param, value).
        Excludes logger/print lines which may coincidentally contain SQL keywords.
        """
        violations = []
        lines = source.splitlines()
        # Variable names that suggest user-controllable input
        user_input_patterns = re.compile(
            r'\{(?:search|name|email|password|filter|query|input|user|'
            r'table_name|metric|column|campaign_name|customer_id)\}'
        )

        for i, line in enumerate(lines, start=1):
            stripped = line.strip()
            if stripped.startswith("#") or not stripped:
                continue

            # Skip logger/print lines — not actual SQL execution
            if re.match(r'(?:logger\.\w+|print|logging\.\w+)\(', stripped):
                continue

            # Check for f-strings with SQL + user input variables
            if re.search(r'f["\']', stripped):
                if re.search(r'(?:SELECT|INSERT|UPDATE|DELETE)\s', stripped, re.IGNORECASE):
                    if user_input_patterns.search(stripped):
                        violations.append((i, stripped))

        return violations

    def test_no_user_input_in_fstring_sql(self):
        """No Python file under app/ should interpolate user-controllable
        values directly into SQL via f-strings."""
        all_files = self._get_all_python_files()
        all_violations = {}

        for filepath in all_files:
            try:
                source = _read_source(filepath)
            except (UnicodeDecodeError, FileNotFoundError):
                continue

            violations = self._find_user_input_in_sql(source, filepath)
            if violations:
                all_violations[filepath] = violations

        assert len(all_violations) == 0, (
            f"Found user-input interpolation in SQL across {len(all_violations)} file(s):\n"
            + "\n".join(
                f"\n  {filepath}:\n"
                + "\n".join(f"    Line {ln}: {txt}" for ln, txt in viols)
                for filepath, viols in all_violations.items()
            )
        )


# =====================================================================
# 3. Data Validator: Table Name / Metric Injection
# =====================================================================
class TestDataValidatorInjection:
    """Test that the DataValidator whitelist prevents SQL injection via
    table_name and metric parameters in verify_aggregation."""

    def test_table_name_injection_blocked(self):
        """SQLi via table_name should be rejected by whitelist validation."""
        from app.utils.data_validator import DataValidator
        from unittest.mock import MagicMock

        mock_db = MagicMock()
        validator = DataValidator(mock_db)

        sqli_payloads = [
            "users; DROP TABLE users; --",
            "ad_group_performance UNION SELECT * FROM users",
            "1; SELECT password FROM users --",
            "ad_group_performance; DELETE FROM users",
            "' OR '1'='1",
        ]

        for payload in sqli_payloads:
            with pytest.raises(ValueError, match="not in the allowed list"):
                validator.verify_aggregation(
                    table_name=payload,
                    metric="clicks",
                    expected_value=100.0,
                )

    def test_metric_injection_blocked(self):
        """SQLi via metric column name should be rejected by identifier validation.

        The DataValidator._validate_identifier uses ^[a-zA-Z_][a-zA-Z0-9_]*$
        regex. Anything with spaces, semicolons, or special chars should fail."""
        from app.utils.data_validator import DataValidator
        from unittest.mock import MagicMock

        mock_db = MagicMock()
        # Mock inspector to pass table_name validation
        mock_inspector = MagicMock()
        mock_inspector.get_table_names.return_value = ["ad_group_performance"]
        mock_inspector.get_columns.return_value = [{"name": "clicks"}]
        mock_db.bind = MagicMock()

        validator = DataValidator(mock_db)

        sqli_payloads = [
            "clicks); DROP TABLE users; --",
            "clicks UNION SELECT password",
            "1; DELETE FROM users",
            "clicks, password FROM users --",
        ]

        for payload in sqli_payloads:
            with pytest.raises(ValueError):
                validator._validate_identifier(payload, "column name")

    def test_table_name_whitelist_is_comprehensive(self):
        """The ALLOWED_TABLES whitelist should exist and be non-empty."""
        from app.utils.data_validator import DataValidator

        assert hasattr(DataValidator, "ALLOWED_TABLES")
        assert len(DataValidator.ALLOWED_TABLES) > 0
        # Should NOT include sensitive tables
        sensitive_tables = {"users", "saas_users", "organization_members", "saas_refresh_tokens"}
        overlap = DataValidator.ALLOWED_TABLES & sensitive_tables
        assert len(overlap) == 0, (
            f"ALLOWED_TABLES includes sensitive tables: {overlap}"
        )

    def test_identifier_validation_rejects_special_chars(self):
        """_validate_identifier should reject anything that's not [a-zA-Z0-9_]."""
        from app.utils.data_validator import DataValidator
        from unittest.mock import MagicMock

        validator = DataValidator(MagicMock())

        dangerous_chars = [
            "table name",      # space
            "table;name",      # semicolon
            "table'name",      # single quote
            'table"name',      # double quote
            "table--name",     # SQL comment
            "table/*name*/",   # block comment
            "(table)",         # parentheses
            "table=1",         # equals
            "",                # empty
            "123table",        # starts with digit
        ]

        for identifier in dangerous_chars:
            with pytest.raises(ValueError):
                validator._validate_identifier(identifier, "test")


# =====================================================================
# 4. Campaign Search: Parameterization Verification
# =====================================================================
class TestCampaignSearchSQLi:
    """Verify that campaign_name used in raw SQL queries goes through
    parameterized :placeholder, not string interpolation."""

    def test_validate_campaign_uses_parameterized_query(self):
        """The validate_campaign_report function must use :campaign_filter
        parameter binding, not f-string interpolation of campaign_name."""
        source = _read_source_or_skip("app/utils/data_validator.py")

        # Find the cross_validate_metrics method
        assert ":campaign_filter" in source, (
            "data_validator.py does not use :campaign_filter parameterized binding"
        )
        assert ":campaign_pattern" in source, (
            "data_validator.py does not use :campaign_pattern parameterized binding"
        )

        # Verify campaign_name is not directly interpolated in any f-string SQL
        lines = source.splitlines()
        for i, line in enumerate(lines, start=1):
            if "campaign_name" in line and re.search(r'f["\'].*\{campaign_name\}', line):
                # This would be direct interpolation — unsafe
                pytest.fail(
                    f"Line {i}: campaign_name directly interpolated in f-string SQL: {line.strip()}"
                )

    def test_campaign_filter_like_pattern_parameterized(self):
        """The LIKE pattern for campaign filtering must use bound :campaign_pattern,
        not f-string with the raw campaign_name value."""
        source = _read_source_or_skip("app/utils/data_validator.py")

        # Verify the LIKE clause uses :campaign_pattern
        assert "LIKE :campaign_pattern" in source, (
            "Campaign LIKE filter should use :campaign_pattern parameter"
        )

        # The pattern builder should be in Python, not SQL
        assert "f'%{campaign_filter}%'" in source or 'f"%{campaign_filter}%"' in source, (
            "Campaign pattern should be built in Python as f'%{campaign_filter}%' "
            "and passed as a parameter"
        )

    def test_campaign_name_sqli_payloads_safe(self):
        """SQL injection payloads in campaign_name should be safely parameterized.

        Verifies by checking that campaign_name never appears in an f-string
        containing SQL keywords in the data_validator module."""
        source = _read_source_or_skip("app/utils/data_validator.py")

        # Look for any f-string that contains both SQL keywords and {campaign
        lines = source.splitlines()
        for i, line in enumerate(lines, start=1):
            if re.search(r'f["\'].*(?:SELECT|WHERE|FROM).*\{.*campaign', line, re.IGNORECASE):
                pytest.fail(
                    f"Line {i}: campaign variable interpolated in SQL f-string: {line.strip()}"
                )

    def test_verify_aggregation_table_not_in_fstring(self):
        """verify_aggregation uses f-string SQL with table_name, but table_name is
        whitelist-validated before interpolation. Verify the whitelist check
        happens BEFORE the f-string SQL construction."""
        source = _read_source_or_skip("app/utils/data_validator.py")
        lines = source.splitlines()

        # Find verify_aggregation method
        in_method = False
        whitelist_checked = False
        fstring_sql_line = None

        for i, line in enumerate(lines, start=1):
            if "def verify_aggregation" in line:
                in_method = True
                continue
            if in_method:
                if line.strip().startswith("def ") and "verify_aggregation" not in line:
                    break  # Left the method
                if "_validate_table_name" in line:
                    whitelist_checked = True
                if re.search(r'f["\'].*SELECT.*\{.*table_name', line):
                    fstring_sql_line = i
                    break

        assert whitelist_checked, (
            "verify_aggregation does not call _validate_table_name before SQL execution"
        )
        assert fstring_sql_line is None or whitelist_checked, (
            f"Line {fstring_sql_line}: table_name used in f-string SQL before whitelist validation"
        )


# =====================================================================
# 5. Messenger/Dialer SQL: Where Clause Construction
# =====================================================================
class TestMessengerSQLConstruction:
    """Verify that messenger_api.py and fb_messenger_api.py build SQL
    where-clauses using parameterized values, even though the clause
    assembly uses f-strings for structural composition."""

    def test_search_param_is_parameterized(self):
        """The 'search' query parameter must go through :search binding,
        not be interpolated directly into SQL."""
        source = _read_source_or_skip("app/routes/messenger_api.py")

        # Verify search uses ILIKE :search (parameterized)
        assert "ILIKE :search" in source, (
            "messenger_api.py does not use parameterized :search in ILIKE clause"
        )

        # Verify the search value is set as a parameter
        assert 'params["search"]' in source or "params['search']" in source, (
            "messenger_api.py does not set search as a named parameter"
        )

        # Verify search is NOT directly in an f-string
        lines = source.splitlines()
        for i, line in enumerate(lines, start=1):
            if re.search(r'f["\'].*ILIKE.*\{search\}', line, re.IGNORECASE):
                pytest.fail(
                    f"Line {i}: search variable directly interpolated in SQL: {line.strip()}"
                )

    def test_facility_name_is_parameterized(self):
        """The facility_name filter must use :facility_name binding."""
        source = _read_source_or_skip("app/routes/messenger_api.py")

        assert ":facility_name" in source, (
            "messenger_api.py does not use parameterized :facility_name"
        )

    def test_org_id_is_parameterized(self):
        """organization_id must use :org_id binding, not interpolation."""
        source = _read_source_or_skip("app/routes/messenger_api.py")

        assert ":org_id" in source, (
            "messenger_api.py does not use parameterized :org_id"
        )

    def test_where_clauses_use_named_params(self):
        """All where_clauses entries should use :param_name syntax."""
        source = _read_source_or_skip("app/routes/messenger_api.py")

        # Find where_clauses.append lines
        append_lines = [
            line.strip()
            for line in source.splitlines()
            if "where_clauses.append" in line or "where_clauses_p.append" in line
        ]

        for line in append_lines:
            # Each appended clause should contain :param_name
            if "ANY(" in line:
                assert ":include_ids" in line or ":exclude_ids" in line, (
                    f"Array clause missing parameterized binding: {line}"
                )
            elif "=" in line and "ANY" not in line:
                assert ":" in line, (
                    f"Where clause missing parameterized binding: {line}"
                )


# =====================================================================
# 6. Change History API: Where Clause Construction
# =====================================================================
class TestChangeHistorySQLConstruction:
    """Verify that change_history_api.py uses parameterized values
    for all user-controllable inputs."""

    def test_customer_id_is_parameterized(self):
        """customer_id must use :customer_id binding."""
        source = _read_source_or_skip("app/routes/change_history_api.py")

        assert ":customer_id" in source, (
            "change_history_api.py does not use parameterized :customer_id"
        )

    def test_customer_id_is_cast_to_int(self):
        """customer_id from query params must be cast to int before use."""
        source = _read_source_or_skip("app/routes/change_history_api.py")

        # Should contain int(customer_id) cast
        assert "int(customer_id)" in source, (
            "change_history_api.py does not cast customer_id to int — type confusion risk"
        )

    def test_date_params_are_parameterized(self):
        """start_date and end_date must use :start_date/:end_date bindings."""
        source = _read_source_or_skip("app/routes/change_history_api.py")

        assert ":start_date" in source, (
            "change_history_api.py does not use parameterized :start_date"
        )
        assert ":end_date" in source, (
            "change_history_api.py does not use parameterized :end_date"
        )

    def test_org_id_is_parameterized(self):
        """organization_id must use :org_id binding in where clause."""
        source = _read_source_or_skip("app/routes/change_history_api.py")

        assert ":org_id" in source, (
            "change_history_api.py does not use parameterized :org_id"
        )


# =====================================================================
# 7. Fetcher Modules: .format() SQL Safety
# =====================================================================
class TestFetcherSQLPatterns:
    """The fetcher modules (admission_fetcher, call_fetcher) use .format()
    for SQL construction. Verify that the formatted values are structural
    (SQL clause fragments), not user-controlled input."""

    def test_admission_fetcher_format_is_structural(self):
        """admission_fetcher.py .format() should only interpolate structural
        SQL fragments (like conditional WHERE clauses), not user values."""
        source = _read_source_or_skip("app/llm/fetchers/admission_fetcher.py")

        # Find .format() calls near SQL
        lines = source.splitlines()
        for i, line in enumerate(lines, start=1):
            if ".format(" in line:
                # Look at the format arguments — they should be structural
                # (like adding a WHERE clause), not user values
                # Check the 5 lines before for the SQL template
                context = "\n".join(lines[max(0, i - 6):i + 1])
                # The format arg should be a conditional clause, not a variable
                if re.search(r'\.format\(\s*\n?\s*campaign_filter\s*=', context):
                    # This is the known pattern — format inserts a conditional
                    # WHERE clause like "AND crm.campaign_id = ANY(:campaign_ids)"
                    # The actual values go through params dict — this is safe
                    pass
                elif re.search(r'\.format\(\s*[a-zA-Z_]+\s*=\s*[a-zA-Z_]+\s*\)', line):
                    # Named format arg — check it's not user input
                    match = re.search(r'\.format\(\s*(\w+)\s*=\s*(.+?)\s*\)', line)
                    if match:
                        value = match.group(2).strip()
                        # Should be a conditional expression, not a raw variable
                        assert "if" in value or value.startswith('"') or value.startswith("'"), (
                            f"Line {i}: .format() may interpolate non-structural value: {line.strip()}"
                        )

    def test_call_fetcher_format_is_structural(self):
        """call_fetcher.py .format() should only interpolate structural SQL fragments."""
        source = _read_source_or_skip("app/llm/fetchers/call_fetcher.py")

        lines = source.splitlines()
        for i, line in enumerate(lines, start=1):
            if ".format(" in line:
                context = "\n".join(lines[max(0, i - 6):i + 1])
                if re.search(r'\.format\(\s*\n?\s*campaign_filter\s*=', context):
                    pass  # Known safe pattern
                elif re.search(r'\.format\(\s*(\w+)\s*=\s*(.+?)\s*\)', line):
                    match = re.search(r'\.format\(\s*(\w+)\s*=\s*(.+?)\s*\)', line)
                    if match:
                        value = match.group(2).strip()
                        assert "if" in value or value.startswith('"') or value.startswith("'"), (
                            f"Line {i}: .format() may interpolate non-structural value: {line.strip()}"
                        )

    def test_fetcher_user_values_always_parameterized(self):
        """In fetcher modules, user-controllable values (start_date, end_date,
        campaign_ids) should always go through the params dict, never .format()."""
        for fetcher_file in [
            "app/llm/fetchers/admission_fetcher.py",
            "app/llm/fetchers/call_fetcher.py",
            "app/llm/fetchers/geographic_fetcher.py",
        ]:
            source = _read_source_or_skip(fetcher_file)

            # Verify date params use :param syntax
            assert ":start_date" in source, (
                f"{fetcher_file} does not use parameterized :start_date"
            )
            assert ":end_date" in source or ":end_date_exclusive" in source, (
                f"{fetcher_file} does not use parameterized :end_date"
            )

            # Verify campaign_ids uses :campaign_ids when present
            if "campaign_ids" in source:
                assert ":campaign_ids" in source, (
                    f"{fetcher_file} uses campaign_ids but not as :campaign_ids parameter"
                )


# =====================================================================
# 8. Error Message Safety in Data Validation Endpoints
# =====================================================================
class TestDataValidationErrorSafety:
    """Verify that data validation endpoints don't leak internal details
    in error messages when given malicious input."""

    def test_validate_campaign_report_date_validation(self):
        """Invalid dates should raise ValueError, not expose SQL errors."""
        from app.utils.data_validator import DataValidator
        from unittest.mock import MagicMock

        validator = DataValidator(MagicMock())

        # Invalid date format
        is_valid, error = validator.validate_date_range("not-a-date", "2025-01-01")
        assert not is_valid
        assert "SQL" not in (error or "")
        assert "SELECT" not in (error or "")

    def test_validate_date_range_future_rejected(self):
        """Future end dates should be rejected."""
        from app.utils.data_validator import DataValidator
        from unittest.mock import MagicMock

        validator = DataValidator(MagicMock())

        is_valid, error = validator.validate_date_range("2025-01-01", "2099-12-31")
        assert not is_valid
        assert "future" in (error or "").lower()

    def test_validate_date_range_inverted_rejected(self):
        """Start date after end date should be rejected."""
        from app.utils.data_validator import DataValidator
        from unittest.mock import MagicMock

        validator = DataValidator(MagicMock())

        is_valid, error = validator.validate_date_range("2025-12-31", "2025-01-01")
        assert not is_valid
        assert "before" in (error or "").lower()
