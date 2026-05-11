"""
Tests for CRM Import Wizard — field mapping, type inference, and API endpoints.

Tests are organized into:
1. Field mapping algorithm (unit tests — no DB)
2. Type inference (unit tests — no DB)
3. Source CRM detection (unit tests — no DB)
4. Object type detection (unit tests — no DB)
5. Custom field name derivation (unit tests — no DB)
6. API endpoint tests (mocked DB/Redis)
"""

import io
import csv
import json
import zipfile
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest


# =============================================================================
# 1. FIELD MAPPING TESTS
# =============================================================================

class TestFieldMapping:
    """Test the field mapping algorithm."""

    def test_salesforce_lead_exact_match(self):
        """Known SF fields map to correct Clarion fields."""
        from app.services.crm_import_mapper import generate_field_mappings

        columns = ["FirstName", "LastName", "Phone", "Email", "Status", "LeadSource"]
        sample = [{"FirstName": "John", "LastName": "Doe", "Phone": "555-1234",
                    "Email": "john@test.com", "Status": "New", "LeadSource": "Web"}]

        result = generate_field_mappings("lead", columns, sample, "salesforce")

        by_col = {m["source_column"]: m for m in result}
        assert by_col["FirstName"]["suggested_target"] == "_first_name"
        assert by_col["FirstName"]["action"] == "map"
        assert by_col["FirstName"]["confidence"] == 1.0
        assert by_col["LastName"]["suggested_target"] == "_last_name"
        assert by_col["Phone"]["suggested_target"] == "contact_phone"
        assert by_col["Email"]["suggested_target"] == "contact_email"
        assert by_col["Status"]["suggested_target"] == "status"
        assert by_col["LeadSource"]["suggested_target"] == "lead_source"

    def test_salesforce_skip_internal_fields(self):
        """SF internal fields (Id, OwnerId, IsDeleted) are auto-skipped."""
        from app.services.crm_import_mapper import generate_field_mappings

        columns = ["Id", "OwnerId", "IsDeleted", "SystemModstamp", "Name"]
        sample = [{"Id": "00Q5f000007qW0B", "OwnerId": "005", "IsDeleted": "false",
                    "SystemModstamp": "2024-01-01", "Name": "Test"}]

        result = generate_field_mappings("lead", columns, sample, "salesforce")
        by_col = {m["source_column"]: m for m in result}

        assert by_col["Id"]["action"] == "skip"
        assert by_col["OwnerId"]["action"] == "skip"
        assert by_col["IsDeleted"]["action"] == "skip"
        assert by_col["SystemModstamp"]["action"] == "skip"
        assert by_col["Name"]["action"] == "map"

    def test_salesforce_contact_mapping(self):
        """SF Contact fields map correctly."""
        from app.services.crm_import_mapper import generate_field_mappings

        columns = ["FirstName", "LastName", "Email", "AccountId", "MailingCity"]
        sample = [{"FirstName": "Jane", "LastName": "Smith", "Email": "jane@test.com",
                    "AccountId": "001ABC", "MailingCity": "Miami"}]

        result = generate_field_mappings("contact", columns, sample, "salesforce")
        by_col = {m["source_column"]: m for m in result}

        assert by_col["FirstName"]["suggested_target"] == "first_name"
        assert by_col["LastName"]["suggested_target"] == "last_name"
        assert by_col["Email"]["suggested_target"] == "email"
        assert by_col["AccountId"]["suggested_target"] == "_account_ref"
        assert by_col["MailingCity"]["suggested_target"] == "mailing_city"

    def test_salesforce_account_mapping(self):
        """SF Account fields map correctly."""
        from app.services.crm_import_mapper import generate_field_mappings

        columns = ["Name", "Type", "Industry", "BillingCity"]
        sample = [{"Name": "Acme Corp", "Type": "Customer", "Industry": "Healthcare",
                    "BillingCity": "New York"}]

        result = generate_field_mappings("account", columns, sample, "salesforce")
        by_col = {m["source_column"]: m for m in result}

        assert by_col["Name"]["suggested_target"] == "name"
        assert by_col["Type"]["suggested_target"] == "account_type"
        assert by_col["Industry"]["suggested_target"] == "industry"
        assert by_col["BillingCity"]["suggested_target"] == "billing_city"

    def test_custom_sf_fields_suggest_custom(self):
        """Unknown SF custom fields (__c) become custom field suggestions."""
        from app.services.crm_import_mapper import generate_field_mappings

        columns = ["My_Custom_Rating__c", "Zebra_Tracking_Code__c"]
        sample = [{"My_Custom_Rating__c": "Hot", "Zebra_Tracking_Code__c": "ZT-001"}] * 5

        result = generate_field_mappings("lead", columns, sample, "salesforce")
        by_col = {m["source_column"]: m for m in result}

        assert by_col["My_Custom_Rating__c"]["action"] == "custom"
        assert by_col["Zebra_Tracking_Code__c"]["action"] == "custom"

    def test_behavioral_health_custom_fields(self):
        """Common BH custom fields map to known Clarion fields."""
        from app.services.crm_import_mapper import generate_field_mappings

        columns = ["Insurance_Name__c", "Policy_Number__c", "VOB_Status__c", "Facility__c"]
        sample = [{"Insurance_Name__c": "Aetna", "Policy_Number__c": "ABC123",
                    "VOB_Status__c": "Complete", "Facility__c": "Wellness Haven"}]

        result = generate_field_mappings("lead", columns, sample, "salesforce")
        by_col = {m["source_column"]: m for m in result}

        assert by_col["Insurance_Name__c"]["suggested_target"] == "insurance_name"
        assert by_col["Insurance_Name__c"]["action"] == "map"
        assert by_col["Policy_Number__c"]["suggested_target"] == "policy_number"
        assert by_col["VOB_Status__c"]["suggested_target"] == "vob_status"
        assert by_col["Facility__c"]["suggested_target"] == "facility_name"

    def test_no_double_mapping(self):
        """Same target field is not mapped to two different source columns."""
        from app.services.crm_import_mapper import generate_field_mappings

        # Both Phone and MobilePhone map to contact_phone — only first should get it
        columns = ["Phone", "MobilePhone"]
        sample = [{"Phone": "555-1111", "MobilePhone": "555-2222"}]

        result = generate_field_mappings("lead", columns, sample, "salesforce")
        mapped_targets = [m["suggested_target"] for m in result if m["action"] == "map"]

        # No duplicates
        assert len(mapped_targets) == len(set(mapped_targets))

    def test_fuzzy_match_unknown_crm(self):
        """Fuzzy matching works for non-Salesforce columns."""
        from app.services.crm_import_mapper import generate_field_mappings

        columns = ["email_address", "phone_number", "full_name"]
        sample = [{"email_address": "a@b.com", "phone_number": "555", "full_name": "Test"}]

        result = generate_field_mappings("lead", columns, sample, "unknown")
        by_col = {m["source_column"]: m for m in result}

        # These should fuzzy-match
        assert by_col["email_address"]["suggested_target"] == "contact_email"
        assert by_col["phone_number"]["suggested_target"] == "contact_phone"


# =============================================================================
# 2. TYPE INFERENCE TESTS
# =============================================================================

class TestTypeInference:
    """Test the type inference from sample values."""

    def test_checkbox_from_bool_values(self):
        from app.services.crm_import_mapper import infer_field_type
        ftype, opts = infer_field_type(["true", "false", "True", "False", "yes", "no"])
        assert ftype == "checkbox"
        assert opts is None

    def test_number_from_integers(self):
        from app.services.crm_import_mapper import infer_field_type
        ftype, opts = infer_field_type(["100", "200", "300", "0", "42"])
        assert ftype == "number"

    def test_currency_from_dollar_values(self):
        from app.services.crm_import_mapper import infer_field_type
        ftype, opts = infer_field_type(["$1,200.00", "$500.50", "$0.99"])
        assert ftype == "currency"

    def test_date_from_iso_format(self):
        from app.services.crm_import_mapper import infer_field_type
        ftype, opts = infer_field_type(["2024-01-15", "2024-02-20", "2024-03-01"])
        assert ftype == "date"

    def test_date_from_us_format(self):
        from app.services.crm_import_mapper import infer_field_type
        ftype, opts = infer_field_type(["01/15/2024", "02/20/2024", "03/01/2024"])
        assert ftype == "date"

    def test_dropdown_from_few_distinct(self):
        from app.services.crm_import_mapper import infer_field_type
        values = ["Red", "Blue", "Green", "Red", "Blue", "Green"] * 5
        ftype, opts = infer_field_type(values)
        assert ftype == "dropdown"
        assert set(opts) == {"Red", "Blue", "Green"}

    def test_text_fallback(self):
        from app.services.crm_import_mapper import infer_field_type
        ftype, opts = infer_field_type(["Some random text", "Another thing", "Different"])
        assert ftype == "text"
        assert opts is None

    def test_empty_values(self):
        from app.services.crm_import_mapper import infer_field_type
        ftype, opts = infer_field_type(["", "", None, ""])
        assert ftype == "text"


# =============================================================================
# 3. SOURCE CRM DETECTION TESTS
# =============================================================================

class TestSourceCRMDetection:
    """Test source CRM detection from filename and columns."""

    def test_salesforce_weekly_export_zip(self):
        from app.services.crm_import_mapper import detect_source_crm
        assert detect_source_crm("WE_00D4x0000030CtOEAU_1.ZIP", []) == "salesforce"

    def test_salesforce_from_columns(self):
        from app.services.crm_import_mapper import detect_source_crm
        cols = ["Id", "IsDeleted", "CreatedDate", "LastModifiedDate", "SystemModstamp", "Name"]
        assert detect_source_crm("data.zip", cols) == "salesforce"

    def test_hubspot_from_columns(self):
        from app.services.crm_import_mapper import detect_source_crm
        cols = ["hs_object_id", "hubspot_owner_id", "firstname", "lastname"]
        assert detect_source_crm("export.csv", cols) == "hubspot"

    def test_unknown_source(self):
        from app.services.crm_import_mapper import detect_source_crm
        assert detect_source_crm("mydata.csv", ["name", "email", "phone"]) == "unknown"


# =============================================================================
# 4. OBJECT TYPE DETECTION TESTS
# =============================================================================

class TestObjectTypeDetection:
    """Test object type detection from CSV filenames."""

    def test_lead_csv(self):
        from app.services.crm_import_mapper import detect_object_type
        obj_type, warning = detect_object_type("Lead.csv")
        assert obj_type == "lead"
        assert warning is None

    def test_contacts_csv(self):
        from app.services.crm_import_mapper import detect_object_type
        obj_type, warning = detect_object_type("Contacts.csv")
        assert obj_type == "contact"
        assert warning is None

    def test_account_csv_case_insensitive(self):
        from app.services.crm_import_mapper import detect_object_type
        obj_type, warning = detect_object_type("ACCOUNT.CSV")
        assert obj_type == "account"

    def test_opportunity_detected(self):
        """CRM3: opportunities are now imported (merged workspace)."""
        from app.services.crm_import_mapper import detect_object_type
        obj_type, warning = detect_object_type("Opportunity.csv")
        assert obj_type == "opportunity"

    def test_unknown_file(self):
        from app.services.crm_import_mapper import detect_object_type
        obj_type, warning = detect_object_type("MyCustomExport.csv")
        assert obj_type is None
        assert warning is not None


# =============================================================================
# 5. CUSTOM FIELD NAME DERIVATION TESTS
# =============================================================================

class TestCustomFieldNameDerivation:
    """Test the field name derivation for custom fields."""

    def test_sf_custom_field(self):
        from app.services.crm_import_service import _derive_field_name
        assert _derive_field_name("Rating__c") == "sf_rating"

    def test_sf_compound_name(self):
        from app.services.crm_import_service import _derive_field_name
        assert _derive_field_name("Annual_Revenue__c") == "sf_annual_revenue"

    def test_plain_column(self):
        from app.services.crm_import_service import _derive_field_name
        assert _derive_field_name("MyField") == "sf_myfield"

    def test_spaces_and_dashes(self):
        from app.services.crm_import_service import _derive_field_name
        result = _derive_field_name("Some Field-Name")
        assert result == "sf_some_field_name"

    def test_truncation(self):
        from app.services.crm_import_service import _derive_field_name
        long_name = "A" * 200 + "__c"
        result = _derive_field_name(long_name)
        assert len(result) <= 100


# =============================================================================
# 6. ZIP EXTRACTION TESTS
# =============================================================================

class TestZipExtraction:
    """Test ZIP file handling."""

    def _make_zip(self, files: dict) -> bytes:
        """Helper to create a ZIP with given {filename: csv_content} pairs."""
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for name, content in files.items():
                zf.writestr(name, content)
        return buf.getvalue()

    def _make_csv(self, headers: list, rows: list) -> str:
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=headers)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
        return buf.getvalue()

    def test_extract_csvs(self):
        from app.routes.crm.import_wizard import _extract_csvs_from_zip
        csv_content = self._make_csv(["Name", "Phone"], [{"Name": "Test", "Phone": "555"}])
        zip_bytes = self._make_zip({"Lead.csv": csv_content, "readme.txt": "ignore me"})

        result = _extract_csvs_from_zip(zip_bytes)
        assert "Lead.csv" in result
        assert "readme.txt" not in result

    def test_nested_csv_in_zip(self):
        from app.routes.crm.import_wizard import _extract_csvs_from_zip
        csv_content = self._make_csv(["Name"], [{"Name": "Test"}])
        zip_bytes = self._make_zip({"data/exports/Contact.csv": csv_content})

        result = _extract_csvs_from_zip(zip_bytes)
        assert "Contact.csv" in result

    def test_parse_csv_utf8(self):
        from app.routes.crm.import_wizard import _parse_csv
        content = "Name,Email\nJohn,john@test.com\nJane,jane@test.com"
        rows = _parse_csv(content.encode("utf-8"))
        assert len(rows) == 2
        assert rows[0]["Name"] == "John"

    def test_parse_csv_utf8_bom(self):
        from app.routes.crm.import_wizard import _parse_csv
        # Simulate a real BOM file: encode plain content with utf-8-sig (adds BOM bytes)
        content = "Name,Email\nTest,t@t.com"
        rows = _parse_csv(content.encode("utf-8-sig"))
        assert len(rows) == 1
        assert "Name" in rows[0]


# =============================================================================
# 7. API ENDPOINT TESTS (mocked)
# =============================================================================

class TestAnalyzeEndpoint:
    """Test the /import-wizard/analyze endpoint using conftest fixtures."""

    def _make_zip(self, files: dict) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for name, content in files.items():
                zf.writestr(name, content)
        return buf.getvalue()

    def _make_csv(self, headers: list, rows: list) -> str:
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=headers)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
        return buf.getvalue()

    def _mock_custom_fields_query(self):
        """Mock the CRMCustomFieldDefinition query since CRM DB tables aren't in test SQLite."""
        mock_query = MagicMock()
        mock_query.filter.return_value = mock_query
        mock_query.all.return_value = []
        return mock_query

    def _patch_crm_query(self):
        """Patch Session.query to return empty when CRMCustomFieldDefinition is queried.
        CRM tables live in a separate DB and don't exist in the test SQLite."""
        from app.models.crm_models import CRMCustomFieldDefinition as RealCFD

        original_query = None

        def _patched_query_factory(session_cls):
            original_query = session_cls.query

            def _patched_query(*args, **kwargs):
                # If querying CRM custom field definitions, return empty
                if args and args[0] is RealCFD:
                    mock_q = MagicMock()
                    mock_q.filter.return_value = mock_q
                    mock_q.all.return_value = []
                    return mock_q
                return original_query(*args, **kwargs)

            return _patched_query

        return _patched_query_factory

    def test_analyze_valid_zip(self, client_a, db_session):
        csv_content = self._make_csv(
            ["Name", "Phone", "Email", "Status"],
            [{"Name": "John Doe", "Phone": "555-1234", "Email": "john@test.com", "Status": "New"}]
        )
        zip_bytes = self._make_zip({"Lead.csv": csv_content})

        # Patch to skip CRM DB queries and Redis
        orig_query = db_session.query
        from app.models.crm_models import CRMCustomFieldDefinition as RealCFD

        def patched_query(*args, **kwargs):
            if args and args[0] is RealCFD:
                m = MagicMock()
                m.filter.return_value = m
                m.all.return_value = []
                return m
            return orig_query(*args, **kwargs)

        with patch.object(db_session, 'query', side_effect=patched_query), \
             patch("app.routes.crm.import_wizard._store_session", return_value=True):
            resp = client_a.post(
                "/crm/import-wizard/analyze",
                files={"file": ("WE_00D4x000_1.ZIP", io.BytesIO(zip_bytes), "application/zip")},
            )

        assert resp.status_code == 200
        data = resp.json()
        assert data["source_crm"] == "salesforce"
        assert len(data["detected_objects"]) == 1
        assert data["detected_objects"][0]["object_type"] == "lead"
        assert data["detected_objects"][0]["row_count"] == 1
        assert data["session_id"]

    def test_analyze_rejects_non_zip_non_csv(self, client_a):
        resp = client_a.post(
            "/crm/import-wizard/analyze",
            files={"file": ("data.txt", io.BytesIO(b"hello"), "text/plain")},
        )
        assert resp.status_code == 400

    def test_analyze_standalone_csv(self, client_a, db_session):
        csv_content = self._make_csv(
            ["Name", "Email"],
            [{"Name": "Test", "Email": "t@t.com"}]
        )
        orig_query = db_session.query
        from app.models.crm_models import CRMCustomFieldDefinition as RealCFD

        def patched_query(*args, **kwargs):
            if args and args[0] is RealCFD:
                m = MagicMock()
                m.filter.return_value = m
                m.all.return_value = []
                return m
            return orig_query(*args, **kwargs)

        with patch.object(db_session, 'query', side_effect=patched_query), \
             patch("app.routes.crm.import_wizard._store_session", return_value=True):
            resp = client_a.post(
                "/crm/import-wizard/analyze",
                files={"file": ("Lead.csv", io.BytesIO(csv_content.encode()), "text/csv")},
            )
        assert resp.status_code == 200
        data = resp.json()
        assert data["detected_objects"][0]["object_type"] == "lead"


class TestTargetFieldsEndpoint:
    """Test the /import-wizard/target-fields endpoint."""

    def test_get_lead_target_fields(self, client_a, db_session):
        orig_query = db_session.query
        from app.models.crm_models import CRMCustomFieldDefinition as RealCFD

        def patched_query(*args, **kwargs):
            if args and args[0] is RealCFD:
                m = MagicMock()
                m.filter.return_value = m
                m.all.return_value = []
                return m
            return orig_query(*args, **kwargs)

        with patch.object(db_session, 'query', side_effect=patched_query):
            resp = client_a.get("/crm/import-wizard/target-fields/lead")
        assert resp.status_code == 200
        fields = resp.json()
        field_names = [f["field_name"] for f in fields]
        assert "contact_name" in field_names
        assert "contact_phone" in field_names
        assert "status" in field_names

    def test_get_contact_target_fields(self, client_a, db_session):
        orig_query = db_session.query
        from app.models.crm_models import CRMCustomFieldDefinition as RealCFD

        def patched_query(*args, **kwargs):
            if args and args[0] is RealCFD:
                m = MagicMock()
                m.filter.return_value = m
                m.all.return_value = []
                return m
            return orig_query(*args, **kwargs)

        with patch.object(db_session, 'query', side_effect=patched_query):
            resp = client_a.get("/crm/import-wizard/target-fields/contact")
        assert resp.status_code == 200
        fields = resp.json()
        field_names = [f["field_name"] for f in fields]
        assert "first_name" in field_names
        assert "last_name" in field_names

    def test_invalid_object_type_rejected(self, client_a):
        resp = client_a.get("/crm/import-wizard/target-fields/invalid")
        assert resp.status_code == 422


# =============================================================================
# 8. IMPORT SERVICE UNIT TESTS
# =============================================================================

class TestImportServiceHelpers:
    """Test import service helper methods."""

    def test_apply_mappings_standard(self):
        from app.services.crm_import_service import CRMImportOrchestrator
        orch = CRMImportOrchestrator.__new__(CRMImportOrchestrator)

        row = {"Name": "John", "Phone": "555", "CustomField__c": "value", "Skip_Me": "x"}
        field_map = {"Name": "contact_name", "Phone": "contact_phone"}
        custom_map = {"CustomField__c": "sf_custom_field"}
        skip_cols = {"Skip_Me"}

        result = orch._apply_mappings(row, field_map, custom_map, skip_cols)
        assert result["contact_name"] == "John"
        assert result["contact_phone"] == "555"
        assert result["_custom_fields"]["sf_custom_field"] == "value"
        assert "Skip_Me" not in result

    def test_parse_datetime_iso(self):
        from app.services.crm_import_service import CRMImportOrchestrator
        orch = CRMImportOrchestrator.__new__(CRMImportOrchestrator)
        dt = orch._parse_datetime("2024-01-15T10:30:00.000Z")
        assert dt is not None
        assert dt.year == 2024
        assert dt.month == 1
        assert dt.day == 15

    def test_parse_datetime_us_format(self):
        from app.services.crm_import_service import CRMImportOrchestrator
        orch = CRMImportOrchestrator.__new__(CRMImportOrchestrator)
        dt = orch._parse_datetime("01/15/2024")
        assert dt is not None
        assert dt.month == 1

    def test_parse_datetime_none(self):
        from app.services.crm_import_service import CRMImportOrchestrator
        orch = CRMImportOrchestrator.__new__(CRMImportOrchestrator)
        assert orch._parse_datetime(None) is None
        assert orch._parse_datetime("") is None

    def test_safe_int(self):
        from app.services.crm_import_service import CRMImportOrchestrator
        assert CRMImportOrchestrator._safe_int("42") == 42
        assert CRMImportOrchestrator._safe_int("1,234") == 1234
        assert CRMImportOrchestrator._safe_int("3.14") == 3
        assert CRMImportOrchestrator._safe_int(None) is None
        assert CRMImportOrchestrator._safe_int("abc") is None
