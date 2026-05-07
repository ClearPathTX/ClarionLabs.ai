"""
CRM Fetcher Mixin.

Provides methods for fetching CRM/lead data, insurance aggregation,
insurance-by-campaign breakdowns, and campaign grouping helpers.
"""

from typing import Dict, List, Optional
from datetime import date as date_type, datetime, timedelta
from zoneinfo import ZoneInfo
from sqlalchemy import func, and_, Integer
from loguru import logger

from app.models.sqlalchemy_models import CRMEnhancement


_UTC = ZoneInfo("UTC")
_DEFAULT_TZ = "America/New_York"


def _to_utc_bounds(start: date_type, end: date_type, tz_name: Optional[str]):
    """Convert calendar-day bounds in the org's TZ into naive-UTC datetimes."""
    try:
        tz = ZoneInfo(tz_name or _DEFAULT_TZ)
    except Exception:
        tz = ZoneInfo(_DEFAULT_TZ)
    start_local = datetime.combine(start, datetime.min.time(), tzinfo=tz)
    end_local = datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=tz)
    return (
        start_local.astimezone(_UTC).replace(tzinfo=None),
        end_local.astimezone(_UTC).replace(tzinfo=None),
    )


class CrmFetcherMixin:
    """Mixin providing CRM data fetching methods. Expects self.db (SQLAlchemy Session)."""

    async def fetch_crm_data(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type
    ) -> Dict:
        """Fetch CRM/lead data."""
        try:
            start_utc, end_utc = _to_utc_bounds(
                start_date, end_date, getattr(self, "org_timezone", None)
            )
            query = self.db.query(CRMEnhancement).filter(
                CRMEnhancement.lead_created_at >= start_utc,
                CRMEnhancement.lead_created_at < end_utc,
            )

            if getattr(self, 'organization_id', None):
                query = query.filter(CRMEnhancement.organization_id == self.organization_id)

            if campaign_ids:
                query = query.filter(CRMEnhancement.campaign_id.in_(campaign_ids))

            leads = query.all()

            total_leads = len(leads)
            vob_verified = sum(1 for l in leads if l.vob_verified)
            admitted = sum(1 for l in leads if l.admitted)

            # Status distribution
            status_dist = {}
            for lead in leads:
                status = lead.status or 'Unknown'
                status_dist[status] = status_dist.get(status, 0) + 1

            # Insurance / B.E.N. aggregation
            insurance_data = self._aggregate_insurance_data(leads)

            result = {
                'total_leads': total_leads,
                'vob_verified': vob_verified,
                'vob_verification_rate': round(vob_verified / total_leads * 100, 2) if total_leads > 0 else 0,
                'admitted': admitted,
                'admission_rate': round(admitted / total_leads * 100, 2) if total_leads > 0 else 0,
                'status_distribution': status_dist,
                'leads_per_campaign': self._group_by_campaign(leads),
            }

            if insurance_data:
                result['insurance'] = insurance_data

            return result

        except Exception as e:
            logger.error(f"Error fetching CRM data: {str(e)}")
            self.db.rollback()
            return {}

    def _aggregate_insurance_data(self, leads: List) -> Optional[Dict]:
        """Aggregate B.E.N. insurance data from CRM leads."""
        try:
            leads_with_coverage = [l for l in leads if l.ben_coverage_status]
            if not leads_with_coverage:
                return None

            total = len(leads)
            active = sum(1 for l in leads_with_coverage if l.ben_coverage_status and (l.ben_coverage_status or '').strip().lower() == 'active')
            inactive = len(leads_with_coverage) - active

            # Deductible stats
            deductibles = [
                float(l.ben_deductible_remaining)
                for l in leads_with_coverage
                if l.ben_deductible_remaining is not None
            ]
            avg_deductible = round(sum(deductibles) / len(deductibles), 2) if deductibles else None

            # Out-of-pocket remaining
            oop_values = [
                float(l.ben_oop_remaining)
                for l in leads_with_coverage
                if l.ben_oop_remaining is not None
            ]
            avg_oop = round(sum(oop_values) / len(oop_values), 2) if oop_values else None

            # Coverage rate by campaign
            coverage_by_campaign = {}
            for lead in leads:
                cname = lead.campaign_name or 'Unknown'
                if cname not in coverage_by_campaign:
                    coverage_by_campaign[cname] = {'total': 0, 'active': 0, 'admitted': 0}
                coverage_by_campaign[cname]['total'] += 1
                if lead.ben_coverage_status and 'active' in (lead.ben_coverage_status or '').lower():
                    coverage_by_campaign[cname]['active'] += 1
                if lead.admitted:
                    coverage_by_campaign[cname]['admitted'] += 1

            campaign_insurance = []
            for cname, data in coverage_by_campaign.items():
                if data['total'] > 0:
                    campaign_insurance.append({
                        'campaign_name': cname,
                        'total_leads': data['total'],
                        'active_coverage': data['active'],
                        'coverage_rate': round(data['active'] / data['total'] * 100, 1),
                        'admitted': data['admitted'],
                        'admit_rate_with_coverage': round(
                            data['admitted'] / data['active'] * 100, 1
                        ) if data['active'] > 0 else 0,
                    })

            campaign_insurance.sort(key=lambda c: c['coverage_rate'], reverse=True)

            # Admission rate: insured vs uninsured
            insured_admits = sum(
                1 for l in leads
                if l.admitted and l.ben_coverage_status and (l.ben_coverage_status or '').strip().lower() == 'active'
            )
            uninsured_admits = sum(
                1 for l in leads
                if l.admitted and (not l.ben_coverage_status or (l.ben_coverage_status or '').strip().lower() != 'active')
            )

            return {
                'leads_checked': len(leads_with_coverage),
                'coverage_rate': round(active / total * 100, 1) if total > 0 else 0,
                'active_coverage': active,
                'inactive_coverage': inactive,
                'avg_deductible_remaining': avg_deductible,
                'avg_oop_remaining': avg_oop,
                'insured_admit_count': insured_admits,
                'uninsured_admit_count': uninsured_admits,
                'coverage_by_campaign': campaign_insurance,
            }
        except Exception as e:
            logger.warning(f"Error aggregating insurance data: {e}")
            return None

    async def fetch_insurance_by_campaign(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        limit: int = 30,
    ) -> List[Dict]:
        """
        Group CRM insurance data by campaign to show which campaigns
        attract insured vs uninsured leads.

        Returns per-campaign: total_leads, insured_count, coverage_rate,
        avg_deductible, insured_admit_rate, overall_admit_rate.
        """
        try:
            logger.info(f"Fetching insurance-by-campaign ({start_date} to {end_date})")

            query = self.db.query(
                CRMEnhancement.campaign_id,
                CRMEnhancement.campaign_name,
                func.count(CRMEnhancement.id).label("total_leads"),
                func.count(
                    func.nullif(CRMEnhancement.ben_is_active, False)
                ).label("insured_count"),
                func.avg(CRMEnhancement.ben_deductible_remaining).label("avg_deductible"),
                func.avg(CRMEnhancement.ben_oop_remaining).label("avg_oop"),
                func.sum(
                    func.cast(CRMEnhancement.admitted == True, Integer)
                ).label("total_admits"),
                func.sum(
                    func.cast(
                        and_(CRMEnhancement.admitted == True, CRMEnhancement.ben_is_active == True),
                        Integer,
                    )
                ).label("insured_admits"),
                func.sum(
                    func.cast(CRMEnhancement.vob_verified == True, Integer)
                ).label("vob_count"),
            ).filter(
                CRMEnhancement.lead_created_at >= start_date,
                CRMEnhancement.lead_created_at < end_date + timedelta(days=1),
                CRMEnhancement.campaign_id.isnot(None),
            )

            if getattr(self, 'organization_id', None):
                query = query.filter(CRMEnhancement.organization_id == self.organization_id)

            if campaign_ids:
                query = query.filter(CRMEnhancement.campaign_id.in_(campaign_ids))

            query = query.group_by(
                CRMEnhancement.campaign_id,
                CRMEnhancement.campaign_name,
            ).order_by(func.count(CRMEnhancement.id).desc()).limit(limit)

            rows = query.all()

            results = []
            for row in rows:
                total = row.total_leads or 0
                insured = row.insured_count or 0
                admits = row.total_admits or 0
                insured_admits = row.insured_admits or 0

                results.append({
                    "campaign_id": row.campaign_id,
                    "campaign_name": row.campaign_name or f"Campaign #{row.campaign_id}",
                    "total_leads": total,
                    "insured_count": insured,
                    "coverage_rate": round(insured / total * 100, 1) if total else 0,
                    "avg_deductible": round(float(row.avg_deductible), 2) if row.avg_deductible else None,
                    "avg_oop_remaining": round(float(row.avg_oop), 2) if row.avg_oop else None,
                    "total_admits": admits,
                    "insured_admits": insured_admits,
                    "overall_admit_rate": round(admits / total * 100, 1) if total else 0,
                    "insured_admit_rate": round(insured_admits / insured * 100, 1) if insured else 0,
                    "vob_count": row.vob_count or 0,
                })

            logger.info(f"Insurance by campaign: {len(results)} campaigns")
            return results

        except Exception as e:
            logger.error(f"Error fetching insurance by campaign: {e}")
            self.db.rollback()
            return []

    def _group_by_campaign(self, leads: List) -> Dict:
        """Group leads by campaign."""
        by_campaign = {}
        for lead in leads:
            campaign_name = lead.campaign_name or 'Unknown'
            if campaign_name not in by_campaign:
                by_campaign[campaign_name] = 0
            by_campaign[campaign_name] += 1
        return by_campaign
