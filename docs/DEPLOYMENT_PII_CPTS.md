# PII Encryption Deployment Checklist — CPTS-Shared Tables

Migration 088 modifies tables shared with CPTS Backend:
- `crm_enhancement`
- `call_level_data`
- `organization_salesforce_leads`
- `organization_salesforce_contacts`

**Both ClarionLabs and CPTS must be coordinated** to avoid plaintext data being written after encryption or hash columns being NULL.

---

## Pre-Deployment Requirements

- [ ] `PII_ENCRYPTION_KEY` generated and stored in AWS Secrets Manager for both ClarionLabs and CPTS
- [ ] `PII_HASH_KEY` generated and stored in AWS Secrets Manager for both ClarionLabs and CPTS
- [ ] Both secrets added to all 5 ECS task definitions (ClarionLabs backend, celery worker, celery beat, Meta Pipeline worker, beat)
- [ ] CPTS Backend task definitions also updated with both keys

---

## Deployment Steps (in order)

### Step 1: Deploy CPTS Backend — Hash Write-Path

Update CPTS Backend to compute hash columns on insert/update for shared tables. CPTS should call `compute_pii_hash()` when writing `contact_phone`, `contact_email`, `contact_name`, `caller_phone`, `email`, `phone`, `name` fields.

**Do NOT enable EncryptedString TypeDecorators on CPTS yet** — the column types haven't been widened to TEXT.

```bash
# Deploy CPTS with hash computation only
AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/deploy-cpts.sh --env production
```

### Step 2: Run ClarionLabs Migration 088

Adds hash columns and widens PII columns to TEXT on shared tables.

```bash
AWS_PROFILE=AdministratorAccess-101248947959 aws ecs run-task \
  --cluster clearpath-prod --task-definition clearpath-backend \
  --launch-type FARGATE \
  --network-configuration 'awsvpcConfiguration={subnets=[subnet-089b98fccbc590247,subnet-08d4c54a342129324],securityGroups=[sg-093af133e442f1a78],assignPublicIp=DISABLED}' \
  --overrides '{"containerOverrides":[{"name":"backend","command":["python","-m","alembic","upgrade","head"]},{"name":"nginx","command":["nginx","-g","daemon off;"]}]}' \
  --region us-east-2
```

### Step 3: Dry-Run Encryption Script

Preview what will be encrypted without writing:

```bash
AWS_PROFILE=AdministratorAccess-101248947959 aws ecs run-task \
  --cluster clearpath-prod --task-definition clearpath-backend \
  --launch-type FARGATE \
  --network-configuration 'awsvpcConfiguration={subnets=[subnet-089b98fccbc590247,subnet-08d4c54a342129324],securityGroups=[sg-093af133e442f1a78],assignPublicIp=DISABLED}' \
  --overrides '{"containerOverrides":[{"name":"backend","command":["python","scripts/encrypt_cpts_tables_data.py","--dry-run"]},{"name":"nginx","command":["nginx","-g","daemon off;"]}]}' \
  --region us-east-2
```

### Step 4: Run Encryption Script (Live)

```bash
AWS_PROFILE=AdministratorAccess-101248947959 aws ecs run-task \
  --cluster clearpath-prod --task-definition clearpath-backend \
  --launch-type FARGATE \
  --network-configuration 'awsvpcConfiguration={subnets=[subnet-089b98fccbc590247,subnet-08d4c54a342129324],securityGroups=[sg-093af133e442f1a78],assignPublicIp=DISABLED}' \
  --overrides '{"containerOverrides":[{"name":"backend","command":["python","scripts/encrypt_cpts_tables_data.py","--batch-size","200"]},{"name":"nginx","command":["nginx","-g","daemon off;"]}]}' \
  --region us-east-2
```

### Step 5: Validate Encryption

Run validation queries against the database:

```sql
-- Check no plaintext PII remains (encrypted values start with 'gAAAAA')
SELECT COUNT(*) AS unencrypted FROM crm_enhancement
WHERE contact_phone IS NOT NULL AND contact_phone NOT LIKE 'gAAAAA%';

SELECT COUNT(*) AS unencrypted FROM call_level_data
WHERE caller_phone IS NOT NULL AND caller_phone NOT LIKE 'gAAAAA%';

SELECT COUNT(*) AS unencrypted FROM organization_salesforce_leads
WHERE email IS NOT NULL AND email NOT LIKE 'gAAAAA%';

SELECT COUNT(*) AS unencrypted FROM organization_salesforce_contacts
WHERE email IS NOT NULL AND email NOT LIKE 'gAAAAA%';

-- Check hash columns are populated
SELECT COUNT(*) AS missing_hash FROM crm_enhancement
WHERE contact_phone IS NOT NULL AND contact_phone_hash IS NULL;

SELECT COUNT(*) AS missing_hash FROM call_level_data
WHERE caller_phone IS NOT NULL AND caller_phone_hash IS NULL;

SELECT COUNT(*) AS missing_hash FROM organization_salesforce_leads
WHERE email IS NOT NULL AND email_hash IS NULL;

SELECT COUNT(*) AS missing_hash FROM organization_salesforce_contacts
WHERE email IS NOT NULL AND email_hash IS NULL;
```

All counts should be 0.

### Step 6: Deploy CPTS Backend — Full Encryption

Now enable `EncryptedString` TypeDecorators on CPTS Backend's shared models. CPTS will now encrypt on write and decrypt on read.

```bash
AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/deploy-cpts.sh --env production
```

### Step 7: Deploy ClarionLabs Backend

```bash
AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/deploy-ecs.sh --env production --wait
```

---

## Rollback Plan

### If encryption breaks CPTS sync:

1. **Revert CPTS Backend** to pre-encryption version (removes TypeDecorators)
2. CPTS will write plaintext again — this is safe because ClarionLabs TypeDecorators handle mixed encrypted/plaintext via `is_pii_encrypted()` detection
3. Do NOT roll back the migration — TEXT columns are backward compatible with plaintext

### If hash lookups return zero results:

1. Verify `PII_HASH_KEY` is identical in both ClarionLabs and CPTS
2. Re-run `encrypt_cpts_tables_data.py` to recompute hashes
3. Check phone normalization consistency (see `_normalize_phone()` in `app/core/pii_encryption.py`)

### If data appears corrupted:

1. Check CloudWatch logs for `"Failed to decrypt PII"` warnings
2. If Fernet `InvalidToken` errors, the encryption key may be wrong
3. Data encrypted with the correct key can always be recovered — Fernet is authenticated encryption, so corrupted ciphertext is detected (not silently garbled)

---

## Key References

| Item | Location |
|------|----------|
| Encryption utilities | `app/core/pii_encryption.py` |
| TypeDecorators | `app/core/pii_types.py` |
| CPTS migration | `alembic/versions/088_encrypt_pii_cpts_tables.py` |
| Encryption script | `scripts/encrypt_cpts_tables_data.py` |
| Key generation | `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| Hash key generation | `python -c "import secrets; print(secrets.token_hex(32))"` |
