# Audit Log Retention Policy

## Overview

Per HIPAA §164.530(j), audit trail records must be retained for a minimum of **7 years** from the date of creation.

## Immutability Guarantee

The `audit_log` table is protected by a PostgreSQL trigger (`trg_audit_log_immutable`) that prevents all `UPDATE` and `DELETE` operations. This was added in migration `093_audit_log_immutable_trigger.py`.

Any attempt to modify or delete an audit row will raise:
```
ERROR: audit_log is append-only: UPDATE operations forbidden
ERROR: audit_log is append-only: DELETE operations forbidden
```

## Authorized Override Process

If an authorized deletion is required (e.g., court order, data correction):

1. **Document the request** — written approval from the HIPAA Privacy Officer and legal counsel
2. **Temporarily drop the trigger**:
   ```sql
   DROP TRIGGER trg_audit_log_immutable ON audit_log;
   ```
3. **Perform the authorized operation** with a witness (two-person rule)
4. **Immediately re-create the trigger**:
   ```sql
   CREATE TRIGGER trg_audit_log_immutable
   BEFORE UPDATE OR DELETE ON audit_log
   FOR EACH ROW EXECUTE FUNCTION prevent_audit_log_modification();
   ```
5. **Log the override** in a separate incident tracking system with: date, approver, reason, rows affected, and witness

## Scaling Recommendations

If the `audit_log` table exceeds **50 million rows**:

- Consider PostgreSQL table partitioning by `created_at` (monthly or quarterly ranges)
- Archive partitions older than 2 years to cold storage (S3 + Athena) while keeping them queryable
- The immutable trigger applies per-partition automatically

## Export Access

Compliance auditors can access the audit trail via:
- **API**: `GET /saas/admin/audit/logs/export` (CSV or JSON, max 10,000 rows per request)
- **Dashboard**: `/saas/audit` (admin-only UI with filters and export button)
