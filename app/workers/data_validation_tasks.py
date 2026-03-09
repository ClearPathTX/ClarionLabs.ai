"""
Daily data validation tasks — detect and alert on data quality issues.

Covers:
  - google_ads_data duplicate (campaign_id, ad_group_id, date) rows
    (prevented by migration 074 unique constraint, but guarded here too in
    case the constraint is ever missing on a new DB or staging environment).
"""

import sqlalchemy as sa
from celery import shared_task
from loguru import logger

from app.db.session import get_unscoped_session
from app.core.config import settings
from app.services.email_service import email_service

# Alert recipient for data-quality issues (platform engineering / admin)
_ALERT_RECIPIENT = getattr(settings, "ADMIN_EMAIL", "benjamin@clearpathtx.com")


@shared_task(name="app.workers.data_validation_tasks.check_google_ads_data_duplicates")
def check_google_ads_data_duplicates() -> dict:
    """
    Scan google_ads_data for duplicate (campaign_id, ad_group_id, date) rows.

    Returns a summary dict with:
      - duplicate_groups: number of (campaign_id, ad_group_id, date) combos with > 1 row
      - extra_rows: total number of excess rows across all duplicate groups
      - sample: up to 5 example rows for the alert body
    """
    db = get_unscoped_session()
    try:
        result = db.execute(sa.text("""
            SELECT
                campaign_id,
                ad_group_id,
                date,
                COUNT(*) AS row_count
            FROM google_ads_data
            GROUP BY campaign_id, ad_group_id, date
            HAVING COUNT(*) > 1
            ORDER BY row_count DESC, date DESC
        """))
        rows = result.fetchall()

        if not rows:
            logger.info("[DataValidation] google_ads_data: no duplicates found ✓")
            return {"duplicate_groups": 0, "extra_rows": 0, "sample": []}

        duplicate_groups = len(rows)
        extra_rows = sum(r.row_count - 1 for r in rows)
        sample = [
            {
                "campaign_id": r.campaign_id,
                "ad_group_id": r.ad_group_id,
                "date": str(r.date),
                "row_count": r.row_count,
            }
            for r in rows[:5]
        ]

        logger.warning(
            f"[DataValidation] google_ads_data: {duplicate_groups} duplicate group(s), "
            f"{extra_rows} extra row(s). Dates affected: "
            f"{sorted({str(r.date) for r in rows})}"
        )

        _send_duplicate_alert(duplicate_groups, extra_rows, sample)

        return {
            "duplicate_groups": duplicate_groups,
            "extra_rows": extra_rows,
            "sample": sample,
        }

    except Exception as exc:
        logger.error(f"[DataValidation] check_google_ads_data_duplicates failed: {exc}")
        raise
    finally:
        db.close()


def _send_duplicate_alert(
    duplicate_groups: int,
    extra_rows: int,
    sample: list,
) -> None:
    """Send an email alert when duplicates are detected."""
    sample_rows_html = "".join(
        f"<tr>"
        f"<td>{r['campaign_id']}</td>"
        f"<td>{r['ad_group_id']}</td>"
        f"<td>{r['date']}</td>"
        f"<td style='color:red;font-weight:bold'>{r['row_count']}</td>"
        f"</tr>"
        for r in sample
    )

    body_html = f"""
    <h2>⚠️ Data Quality Alert — google_ads_data duplicates detected</h2>
    <p>
      The daily data validation job found <strong>{duplicate_groups} duplicate group(s)</strong>
      ({extra_rows} extra row(s)) in <code>google_ads_data</code>.
      Any query that includes the affected dates will double-count clicks,
      impressions, and cost for those (campaign, ad group, date) combinations.
    </p>
    <table border="1" cellpadding="6" cellspacing="0" style="border-collapse:collapse">
      <thead>
        <tr>
          <th>campaign_id</th>
          <th>ad_group_id</th>
          <th>date</th>
          <th>row_count</th>
        </tr>
      </thead>
      <tbody>
        {sample_rows_html}
      </tbody>
    </table>
    {"<p>…and more.</p>" if duplicate_groups > 5 else ""}
    <hr/>
    <p style="font-size:12px;color:#666">
      Fix: run migration 074 (dedup + unique constraint) or execute:<br/>
      <code>DELETE FROM google_ads_data WHERE id NOT IN
      (SELECT MIN(id) FROM google_ads_data GROUP BY campaign_id, ad_group_id, date)</code>
    </p>
    """

    body_text = (
        f"DATA QUALITY ALERT\n\n"
        f"google_ads_data has {duplicate_groups} duplicate group(s) "
        f"({extra_rows} extra rows).\n\n"
        f"Sample:\n"
        + "\n".join(
            f"  campaign={r['campaign_id']} ad_group={r['ad_group_id']} "
            f"date={r['date']} count={r['row_count']}"
            for r in sample
        )
    )

    try:
        email_service.send_email(
            to_email=_ALERT_RECIPIENT,
            subject=f"[ClarionLabs] Data Quality Alert: {duplicate_groups} duplicate row group(s) in google_ads_data",
            body_html=body_html,
            body_text=body_text,
        )
        logger.info(f"[DataValidation] Alert email sent to {_ALERT_RECIPIENT}")
    except Exception as exc:
        # Never let email failure mask the duplicate detection result
        logger.error(f"[DataValidation] Failed to send alert email: {exc}")
