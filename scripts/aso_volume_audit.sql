-- ASO/self-insured trust volume audit
--
-- Runs the SQL-queryable subset of the StediService._detect_aso_thin_pattern
-- detector retroactively across stored ben_eligibility_checks rows.
--
-- This is an UPPER BOUND. The Python detector also requires that the raw 271
-- response contain at least one benefitsInformation entry with code "U" (EB*U
-- Contact Following Entity). That condition can't be evaluated in SQL because
-- response_payload is stored as EncryptedJSON. Real ASO volume is some
-- fraction of these candidate counts.
--
-- For a tight estimate, run the Python detector against decrypted payloads on
-- a sample. The upper bound is sufficient for the build-vs-not decision.

-- ============================================================================
-- Define the ASO-candidate filter once as a CTE
-- ============================================================================

WITH aso_candidates AS (
    SELECT
        c.id,
        c.organization_id,
        c.created_at,
        c.payer_name_from_response,
        COALESCE(c.subscriber_group_number, c.group_number_from_response) AS group_number,
        c.group_name,
        c.plan_name,
        c.administered_by_name
    FROM ben_eligibility_checks c
    WHERE c.status = 'success'
      AND c.is_active IS TRUE
      AND (c.subscriber_group_number IS NOT NULL
           OR c.group_number_from_response IS NOT NULL)
      -- All cost-bearing fields NULL — the Python detector's condition 3
      AND c.copay_amount               IS NULL
      AND c.coinsurance_percent        IS NULL
      AND c.copay_oon_amount           IS NULL
      AND c.coinsurance_oon_percent    IS NULL
      AND c.ind_deductible_total       IS NULL
      AND c.ind_deductible_remaining   IS NULL
      AND c.fam_deductible_total       IS NULL
      AND c.fam_deductible_remaining   IS NULL
      AND c.ind_deductible_oon_total   IS NULL
      AND c.fam_deductible_oon_total   IS NULL
      AND c.ind_oop_max                IS NULL
      AND c.ind_oop_remaining          IS NULL
      AND c.fam_oop_max                IS NULL
      AND c.fam_oop_remaining          IS NULL
      AND c.mh_copay                   IS NULL
      AND c.mh_coinsurance_percent     IS NULL
      AND c.sa_copay                   IS NULL
      AND c.sa_coinsurance_percent     IS NULL
)

-- ============================================================================
-- Q1: Volume — what fraction of last-90-day successful checks are ASO?
-- ============================================================================

SELECT
    'Q1: last-90-day volume' AS report,
    (SELECT COUNT(*) FROM ben_eligibility_checks
      WHERE status = 'success'
        AND created_at >= NOW() - INTERVAL '90 days') AS successful_checks_90d,
    (SELECT COUNT(*) FROM aso_candidates
      WHERE created_at >= NOW() - INTERVAL '90 days') AS aso_candidates_90d,
    ROUND(
        100.0 * (SELECT COUNT(*) FROM aso_candidates WHERE created_at >= NOW() - INTERVAL '90 days')
        / NULLIF((SELECT COUNT(*) FROM ben_eligibility_checks
                   WHERE status = 'success' AND created_at >= NOW() - INTERVAL '90 days'), 0),
        2
    ) AS aso_pct_of_successful;


-- ============================================================================
-- Q2: Concentration — long-tail vs head, by group_number
-- (Re-run separately. The CTE above is scoped per-statement.)
-- ============================================================================

WITH aso_candidates AS (
    SELECT
        COALESCE(c.subscriber_group_number, c.group_number_from_response) AS group_number,
        c.payer_name_from_response,
        c.administered_by_name,
        c.group_name,
        c.created_at
    FROM ben_eligibility_checks c
    WHERE c.status = 'success'
      AND c.is_active IS TRUE
      AND (c.subscriber_group_number IS NOT NULL
           OR c.group_number_from_response IS NOT NULL)
      AND c.copay_amount               IS NULL
      AND c.coinsurance_percent        IS NULL
      AND c.copay_oon_amount           IS NULL
      AND c.coinsurance_oon_percent    IS NULL
      AND c.ind_deductible_total       IS NULL
      AND c.ind_deductible_remaining   IS NULL
      AND c.fam_deductible_total       IS NULL
      AND c.fam_deductible_remaining   IS NULL
      AND c.ind_deductible_oon_total   IS NULL
      AND c.fam_deductible_oon_total   IS NULL
      AND c.ind_oop_max                IS NULL
      AND c.ind_oop_remaining          IS NULL
      AND c.fam_oop_max                IS NULL
      AND c.fam_oop_remaining          IS NULL
      AND c.mh_copay                   IS NULL
      AND c.mh_coinsurance_percent     IS NULL
      AND c.sa_copay                   IS NULL
      AND c.sa_coinsurance_percent     IS NULL
      AND c.created_at >= NOW() - INTERVAL '90 days'
),
by_group AS (
    SELECT
        group_number,
        MAX(payer_name_from_response)  AS payer_name,
        MAX(administered_by_name)      AS administered_by,
        MAX(group_name)                AS group_name,
        COUNT(*)                       AS check_count
    FROM aso_candidates
    GROUP BY group_number
),
ranked AS (
    SELECT
        bg.*,
        ROW_NUMBER() OVER (ORDER BY check_count DESC) AS rank,
        SUM(check_count) OVER ()                       AS total_aso_checks,
        SUM(check_count) OVER (ORDER BY check_count DESC
                               ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS cumulative_checks
    FROM by_group bg
)
SELECT
    rank,
    group_number,
    payer_name,
    administered_by,
    group_name,
    check_count,
    ROUND(100.0 * check_count / NULLIF(total_aso_checks, 0), 2) AS pct_of_aso,
    ROUND(100.0 * cumulative_checks / NULLIF(total_aso_checks, 0), 2) AS cumulative_pct
FROM ranked
WHERE rank <= 20
ORDER BY rank;


-- ============================================================================
-- Q3: Summary stats — head vs tail
-- ============================================================================

WITH aso_candidates AS (
    SELECT
        COALESCE(c.subscriber_group_number, c.group_number_from_response) AS group_number
    FROM ben_eligibility_checks c
    WHERE c.status = 'success'
      AND c.is_active IS TRUE
      AND (c.subscriber_group_number IS NOT NULL
           OR c.group_number_from_response IS NOT NULL)
      AND c.copay_amount               IS NULL
      AND c.coinsurance_percent        IS NULL
      AND c.copay_oon_amount           IS NULL
      AND c.coinsurance_oon_percent    IS NULL
      AND c.ind_deductible_total       IS NULL
      AND c.ind_deductible_remaining   IS NULL
      AND c.fam_deductible_total       IS NULL
      AND c.fam_deductible_remaining   IS NULL
      AND c.ind_deductible_oon_total   IS NULL
      AND c.fam_deductible_oon_total   IS NULL
      AND c.ind_oop_max                IS NULL
      AND c.ind_oop_remaining          IS NULL
      AND c.fam_oop_max                IS NULL
      AND c.fam_oop_remaining          IS NULL
      AND c.mh_copay                   IS NULL
      AND c.mh_coinsurance_percent     IS NULL
      AND c.sa_copay                   IS NULL
      AND c.sa_coinsurance_percent     IS NULL
      AND c.created_at >= NOW() - INTERVAL '90 days'
),
by_group AS (
    SELECT group_number, COUNT(*) AS check_count
    FROM aso_candidates
    GROUP BY group_number
),
ranked AS (
    SELECT
        check_count,
        ROW_NUMBER() OVER (ORDER BY check_count DESC) AS rank
    FROM by_group
)
SELECT
    'Q3: concentration' AS report,
    (SELECT COUNT(*) FROM by_group)                                       AS unique_group_numbers,
    (SELECT SUM(check_count) FROM by_group)                               AS total_aso_checks_90d,
    (SELECT SUM(check_count) FROM ranked WHERE rank <= 20)                AS top20_check_count,
    ROUND(100.0 * (SELECT SUM(check_count) FROM ranked WHERE rank <= 20)
                / NULLIF((SELECT SUM(check_count) FROM by_group), 0), 2)  AS top20_pct_of_aso,
    (SELECT COUNT(*) FROM by_group WHERE check_count = 1)                 AS singleton_groups,
    ROUND(100.0 * (SELECT COUNT(*) FROM by_group WHERE check_count = 1)
                / NULLIF((SELECT COUNT(*) FROM by_group), 0), 2)          AS singleton_pct;
