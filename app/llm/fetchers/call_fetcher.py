"""
Call data fetcher mixin for the AI Analyst data pipeline.

Provides methods for fetching call tracking data, aggregated call metrics,
and full attribution chains (keyword -> click -> call -> lead -> admit).
"""

from typing import Dict, List, Optional
from datetime import date as date_type, timedelta

from sqlalchemy import func, or_
from loguru import logger

from app.models.sqlalchemy_models import CallLevelData


# Accepted values for the ``source_filter`` kwarg on ``fetch_call_data``.
# ``None`` is also valid (no filter applied).
_ALLOWED_SOURCE_FILTERS = {None, "google_ads", "meta"}

# Accepted values for ``state_sort_by``. ``call_count`` is the default —
# state ranking was previously sorted by avg_duration_seconds, which
# surfaced statistically-noisy low-volume states. See ClickUp 86e0tmned.
_ALLOWED_STATE_SORTS = {"call_count", "avg_duration"}


def _apply_source_filter(query, source_filter: Optional[str]):
    """Apply a source_filter clause to a call-level query.

    Valid values:
      - None           → no filter (default behaviour).
      - "google_ads"   → gclid IS NOT NULL
                         OR utm_source ILIKE 'google%'
                         OR tracking_source ILIKE '%google%'.
      - "meta"         → utm_source ILIKE 'facebook%'/'meta%'/'instagram%'
                         OR tracking_source ILIKE '%facebook%'
                         OR source ILIKE '%facebook%'/'%meta%'/'%instagram%'.
    """
    if source_filter is None:
        return query
    if source_filter == "google_ads":
        return query.filter(
            or_(
                CallLevelData.gclid.isnot(None),
                CallLevelData.utm_source.ilike("google%"),
                CallLevelData.tracking_source.ilike("%google%"),
            )
        )
    if source_filter == "meta":
        return query.filter(
            or_(
                CallLevelData.utm_source.ilike("facebook%"),
                CallLevelData.utm_source.ilike("meta%"),
                CallLevelData.utm_source.ilike("instagram%"),
                CallLevelData.tracking_source.ilike("%facebook%"),
                CallLevelData.tracking_source.ilike("%meta%"),
                CallLevelData.tracking_source.ilike("%instagram%"),
                CallLevelData.source.ilike("%facebook%"),
                CallLevelData.source.ilike("%meta%"),
                CallLevelData.source.ilike("%instagram%"),
            )
        )
    logger.warning(
        f"[call_fetcher] Unknown source_filter={source_filter!r}; "
        f"skipping filter. Allowed: {_ALLOWED_SOURCE_FILTERS}"
    )
    return query


class CallFetcherMixin:
    """Mixin providing call-level data fetching capabilities for the DataFetcher."""

    async def fetch_call_data(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
        limit: int = 10000,
        filters: Optional[Dict] = None,
        aggregation: str = 'average',
        dimensions: List[str] = None,
        comparisons: List[Dict] = None,
        source_filter: Optional[str] = None,
        state_sort_by: str = "call_count",
    ) -> Dict:
        """
        Fetch call tracking data with enhanced filtering, aggregations, and grouping.
        """
        try:
            # Validate knobs up-front for fast, clear failure.
            if source_filter not in _ALLOWED_SOURCE_FILTERS:
                logger.warning(
                    f"[call_fetcher] Ignoring unknown source_filter={source_filter!r}. "
                    f"Allowed: {_ALLOWED_SOURCE_FILTERS}"
                )
                source_filter = None
            if state_sort_by not in _ALLOWED_STATE_SORTS:
                logger.warning(
                    f"[call_fetcher] Unknown state_sort_by={state_sort_by!r}; "
                    f"falling back to 'call_count'"
                )
                state_sort_by = "call_count"

            base_date_filter = [
                CallLevelData.call_datetime >= start_date,
                CallLevelData.call_datetime < end_date + timedelta(days=1)
            ]

            # Tenant isolation — defense-in-depth alongside RLS
            if getattr(self, 'organization_id', None):
                base_date_filter.append(CallLevelData.organization_id == self.organization_id)

            # Compute raw total (all event types) before applying qualified filter
            raw_query = self.db.query(func.count(CallLevelData.call_id)).filter(*base_date_filter)
            if campaign_ids:
                raw_query = raw_query.filter(CallLevelData.campaign_id.in_(campaign_ids))
            raw_query = _apply_source_filter(raw_query, source_filter)
            raw_total_calls = raw_query.scalar() or 0

            # Qualified call definition: inbound phone call with meaningful duration
            # Excludes outbound dials, form submissions, SMS threads, voicemails, etc.
            QUALIFIED_DURATION_THRESHOLD = 30
            query = self.db.query(CallLevelData).filter(
                *base_date_filter,
                CallLevelData.direction == 'inbound',
                CallLevelData.call_duration_seconds > QUALIFIED_DURATION_THRESHOLD
            )
            if campaign_ids:
                query = query.filter(CallLevelData.campaign_id.in_(campaign_ids))
            query = _apply_source_filter(query, source_filter)
            if filters:
                if filters.get('states'):
                    query = query.filter(CallLevelData.state.in_(filters['states']))
                    logger.info(f"Filtering by states: {filters['states']}")
                if filters.get('zip_codes'):
                    query = query.filter(CallLevelData.zip_code.in_(filters['zip_codes']))
                    logger.info(f"Filtering by ZIP codes: {filters['zip_codes']}")
                if filters.get('keywords'):
                    query = query.filter(CallLevelData.keyword.in_(filters['keywords']))
                    logger.info(f"Filtering by keywords: {filters['keywords']}")
                if filters.get('outcomes'):
                    query = query.filter(CallLevelData.call_outcome.in_(filters['outcomes']))
                    logger.info(f"Filtering by outcomes: {filters['outcomes']}")
                if filters.get('duration_min') is not None:
                    query = query.filter(CallLevelData.call_duration_seconds >= filters['duration_min'])
                    logger.info(f"Filtering by min duration: {filters['duration_min']}s")
                if filters.get('duration_max') is not None:
                    query = query.filter(CallLevelData.call_duration_seconds <= filters['duration_max'])
                    logger.info(f"Filtering by max duration: {filters['duration_max']}s")

            top_n_limit = None
            if comparisons:
                for comparison in comparisons:
                    if comparison.get('operator') == 'top_n':
                        top_n_limit = comparison.get('value', limit)
                        logger.info(f"Applying top_n limit: {top_n_limit}")
                        break

            if dimensions and len(dimensions) > 0:
                logger.info(f"Building dynamic aggregation query with dimensions: {dimensions}")
                return await self._fetch_aggregated_call_data(
                    query, dimensions, aggregation, top_n_limit or limit, start_date, end_date
                )

            # Totals query mirrors the qualified filter already applied to `query`
            total_calls_query = self.db.query(
                func.count(CallLevelData.call_id).label('total_calls'),
                func.sum(CallLevelData.call_duration_seconds).label('total_duration'),
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration')
            ).filter(
                *base_date_filter,
                CallLevelData.direction == 'inbound',
                CallLevelData.call_duration_seconds > QUALIFIED_DURATION_THRESHOLD
            )
            if campaign_ids:
                total_calls_query = total_calls_query.filter(CallLevelData.campaign_id.in_(campaign_ids))
            total_calls_query = _apply_source_filter(total_calls_query, source_filter)
            if filters:
                if filters.get('states'):
                    total_calls_query = total_calls_query.filter(CallLevelData.state.in_(filters['states']))
                if filters.get('zip_codes'):
                    total_calls_query = total_calls_query.filter(CallLevelData.zip_code.in_(filters['zip_codes']))
                if filters.get('keywords'):
                    total_calls_query = total_calls_query.filter(CallLevelData.keyword.in_(filters['keywords']))
                if filters.get('outcomes'):
                    total_calls_query = total_calls_query.filter(CallLevelData.call_outcome.in_(filters['outcomes']))
                if filters.get('duration_min') is not None:
                    total_calls_query = total_calls_query.filter(CallLevelData.call_duration_seconds >= filters['duration_min'])
                if filters.get('duration_max') is not None:
                    total_calls_query = total_calls_query.filter(CallLevelData.call_duration_seconds <= filters['duration_max'])

            # Also compute avg talk_time (pure conversation, excludes ring)
            total_calls_query = total_calls_query.add_columns(
                func.avg(CallLevelData.talk_time).label('avg_talk_time')
            )
            totals_result = total_calls_query.one()
            total_calls = totals_result.total_calls or 0
            total_duration = int(totals_result.total_duration or 0)
            avg_duration = float(totals_result.avg_duration or 0)
            avg_talk_time = float(totals_result.avg_talk_time or 0)

            logger.info(f"Call data TRUE totals: {total_calls} calls, {total_duration}s total duration, {avg_duration:.2f}s avg")

            calls = query.limit(top_n_limit or limit).all()
            logger.info(f"Fetched {len(calls)} call records (sample from {total_calls} total)")

            outcome_query = self.db.query(
                CallLevelData.call_outcome,
                func.count(CallLevelData.call_id).label('count')
            ).filter(
                *base_date_filter,
                CallLevelData.direction == 'inbound',
                CallLevelData.call_duration_seconds > QUALIFIED_DURATION_THRESHOLD
            )
            if campaign_ids:
                outcome_query = outcome_query.filter(CallLevelData.campaign_id.in_(campaign_ids))
            outcome_query = _apply_source_filter(outcome_query, source_filter)
            if filters:
                if filters.get('states'):
                    outcome_query = outcome_query.filter(CallLevelData.state.in_(filters['states']))
                if filters.get('outcomes'):
                    outcome_query = outcome_query.filter(CallLevelData.call_outcome.in_(filters['outcomes']))
            outcome_results = outcome_query.group_by(CallLevelData.call_outcome).all()
            outcomes = {(row.call_outcome or 'Unknown'): row.count for row in outcome_results}

            gender_dist = {}
            age_groups = {'18-24': 0, '25-34': 0, '35-44': 0, '45-54': 0, '55+': 0, 'Unknown': 0}
            for call in calls:
                gender = call.caller_gender or 'Unknown'
                gender_dist[gender] = gender_dist.get(gender, 0) + 1
                age = call.caller_age
                if age:
                    if age < 25: age_groups['18-24'] += 1
                    elif age < 35: age_groups['25-34'] += 1
                    elif age < 45: age_groups['35-44'] += 1
                    elif age < 55: age_groups['45-54'] += 1
                    else: age_groups['55+'] += 1
                else:
                    age_groups['Unknown'] += 1

            state_query = self.db.query(
                CallLevelData.state,
                func.count(CallLevelData.call_id).label('call_count'),
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration_seconds'),
                func.sum(CallLevelData.call_duration_seconds).label('total_duration_seconds')
            ).filter(
                *base_date_filter,
                CallLevelData.direction == 'inbound',
                CallLevelData.call_duration_seconds > QUALIFIED_DURATION_THRESHOLD,
                CallLevelData.state.isnot(None)
            )
            if campaign_ids:
                state_query = state_query.filter(CallLevelData.campaign_id.in_(campaign_ids))
            state_query = _apply_source_filter(state_query, source_filter)
            state_metrics_raw = state_query.group_by(CallLevelData.state).all()
            state_metrics = [
                {
                    'state': row.state,
                    'call_count': row.call_count,
                    'avg_duration_seconds': round(row.avg_duration_seconds, 2) if row.avg_duration_seconds else 0,
                    'total_duration_seconds': row.total_duration_seconds or 0
                }
                for row in state_metrics_raw
            ]
            # ClickUp 86e0tmned — default rank by call volume, not avg duration.
            # Avg duration is noisy for low-volume states (one long call skews
            # a state with 2 total calls above NY/TX). Call volume is a better
            # default signal for "which states are driving traffic?".
            if state_sort_by == "avg_duration":
                state_metrics.sort(key=lambda x: x['avg_duration_seconds'], reverse=True)
            else:
                state_metrics.sort(key=lambda x: x['call_count'], reverse=True)

            city_query = self.db.query(
                CallLevelData.city,
                CallLevelData.state,
                func.count(CallLevelData.call_id).label('call_count'),
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration_seconds')
            ).filter(
                *base_date_filter,
                CallLevelData.direction == 'inbound',
                CallLevelData.call_duration_seconds > QUALIFIED_DURATION_THRESHOLD,
                CallLevelData.city.isnot(None),
                CallLevelData.state.isnot(None)
            )
            if campaign_ids:
                city_query = city_query.filter(CallLevelData.campaign_id.in_(campaign_ids))
            city_query = _apply_source_filter(city_query, source_filter)
            city_metrics_raw = city_query.group_by(
                CallLevelData.city, CallLevelData.state
            ).order_by(
                func.count(CallLevelData.call_id).desc()
            ).limit(20).all()
            city_metrics = [
                {
                    'city': row.city,
                    'state': row.state,
                    'call_count': row.call_count,
                    'avg_duration_seconds': round(row.avg_duration_seconds, 2) if row.avg_duration_seconds else 0
                }
                for row in city_metrics_raw
            ]

            # ----------------------------------------------------------------
            # Keyword / UTM-content → call quality aggregation
            # Used as ad copy intent proxy when RSA headline text is unavailable
            # ----------------------------------------------------------------
            keyword_quality = self._fetch_keyword_call_quality(
                base_date_filter, campaign_ids, QUALIFIED_DURATION_THRESHOLD,
                source_filter=source_filter,
            )

            return {
                'total_calls': total_calls,
                'raw_total_calls': raw_total_calls,
                'qualified_call_threshold_seconds': QUALIFIED_DURATION_THRESHOLD,
                'total_duration_seconds': total_duration,
                'average_duration_seconds': round(avg_duration, 2),
                'average_talk_time_seconds': round(avg_talk_time, 2),
                'call_outcomes': outcomes,
                'gender_distribution': gender_dist,
                'age_distribution': age_groups,
                'state_metrics': state_metrics,
                'city_metrics': city_metrics,
                'keyword_call_quality': keyword_quality,
                # NOTE: duration_seconds and talk_time are intentionally excluded
                # from individual records. Individual values are NOT representative
                # of keyword-level performance — use average_talk_time_seconds or
                # keyword_call_quality for any duration/talk-time analysis.
                'calls': [
                    {
                        'call_id': c.call_id,
                        'campaign_id': c.campaign_id,
                        'datetime': c.call_datetime.isoformat() if c.call_datetime else None,
                        'outcome': c.call_outcome,
                        'gender': c.caller_gender,
                        'age': c.caller_age,
                        'gclid': c.gclid,
                        'keyword': c.keyword,
                        'search_term': c.search_term,
                        'landing_page_url': c.landing_page_url,
                        'tracking_number': c.tracking_number,
                        'tracking_source': c.tracking_source,
                        'source': c.source,
                        'ctm_account_id': c.ctm_account_id,
                        'is_first_call': c.is_first_call,
                        'agent_name': c.agent_name,
                        'city': c.city,
                        'state': c.state,
                    }
                    for c in calls[:50]
                ]
            }
        except Exception as e:
            logger.error(f"Error fetching call data: {str(e)}")
            self.db.rollback()
            return {}

    def _fetch_keyword_call_quality(
        self,
        base_date_filter: list,
        campaign_ids: Optional[List[int]],
        duration_threshold: int,
        source_filter: Optional[str] = None,
    ) -> Dict:
        """
        Aggregate call quality metrics by keyword and utm_content.

        These are the best available proxies for ad copy intent when RSA
        headline/description text is not populated in the ads_performance sync.

        Returns a dict with two lists:
          - by_keyword: top keywords ranked by avg talk time (min 3 calls)
          - by_utm_content: utm_content variants ranked by avg talk time (min 3 calls)
        """
        try:
            from sqlalchemy import case as sa_case

            qualified_filter = [
                *base_date_filter,
                CallLevelData.direction == 'inbound',
                CallLevelData.call_duration_seconds > duration_threshold,
            ]

            def _build_quality_rows(group_col, label_col_name: str, min_calls: int = 3) -> List[Dict]:
                answered_expr = sa_case(
                    (CallLevelData.call_outcome == 'answered', 1),
                    else_=0,
                )
                five_min_expr = sa_case(
                    (CallLevelData.talk_time >= 300, 1),
                    else_=0,
                )
                q = (
                    self.db.query(
                        group_col.label('label'),
                        func.count(CallLevelData.call_id).label('calls'),
                        func.sum(answered_expr).label('answered'),
                        func.sum(five_min_expr).label('five_min_plus'),
                        func.avg(CallLevelData.talk_time).label('avg_talk_sec'),
                        func.avg(CallLevelData.call_duration_seconds).label('avg_dur_sec'),
                        func.avg(CallLevelData.likelihood).label('avg_likelihood'),
                    )
                    .filter(*qualified_filter, group_col.isnot(None), group_col != '')
                )
                if campaign_ids:
                    q = q.filter(CallLevelData.campaign_id.in_(campaign_ids))
                q = _apply_source_filter(q, source_filter)
                rows = (
                    q.group_by(group_col)
                    .having(func.count(CallLevelData.call_id) >= min_calls)
                    .order_by(func.avg(CallLevelData.talk_time).desc().nullslast())
                    .limit(25)
                    .all()
                )

                result = []
                for r in rows:
                    calls = r.calls or 0
                    answered = r.answered or 0
                    five_min = r.five_min_plus or 0
                    result.append({
                        label_col_name: r.label,
                        'calls': calls,
                        'answer_rate_pct': round(answered / calls * 100, 1) if calls else 0,
                        'pct_5min_plus': round(five_min / calls * 100, 1) if calls else 0,
                        'avg_talk_sec': round(float(r.avg_talk_sec or 0)),
                        'avg_duration_sec': round(float(r.avg_dur_sec or 0)),
                        'avg_likelihood': round(float(r.avg_likelihood or 0), 1),
                    })
                return result

            by_keyword = _build_quality_rows(CallLevelData.keyword, 'keyword')
            by_utm = _build_quality_rows(CallLevelData.utm_content, 'utm_content')

            return {
                'note': (
                    'RSA headline/description text is not available in the sync. '
                    'Keyword and utm_content are the best proxies for ad copy intent.'
                ),
                'by_keyword': by_keyword,
                'by_utm_content': by_utm,
            }
        except Exception as e:
            logger.warning(f"Could not compute keyword_call_quality (non-blocking): {e}")
            return {}

    async def _fetch_aggregated_call_data(
        self,
        base_query,
        dimensions: List[str],
        aggregation: str,
        limit: int,
        start_date: date_type,
        end_date: date_type
    ) -> Dict:
        """Fetch call data with dynamic GROUP BY and aggregation support."""
        from sqlalchemy import desc, asc, text

        dimension_column_map = {
            'state': CallLevelData.state,
            'keyword': CallLevelData.keyword,
            'landing_page': CallLevelData.landing_page_url,
            'outcome': CallLevelData.call_outcome,
            'city': CallLevelData.city,
            'zip_code': CallLevelData.zip_code,
            'campaign': CallLevelData.campaign_id,
            'tracking_source': CallLevelData.tracking_source,
            'tracking_number': CallLevelData.tracking_number,
            'source': CallLevelData.source,
            'agent_name': CallLevelData.agent_name,
        }

        group_columns = []
        for dim in dimensions:
            if dim in dimension_column_map:
                group_columns.append(dimension_column_map[dim])
            else:
                logger.warning(f"Unknown dimension: {dim}, skipping")

        if not group_columns:
            logger.error("No valid group columns found, returning empty result")
            return {}

        if aggregation == 'median':
            agg_expr = func.percentile_cont(0.5).within_group(
                CallLevelData.call_duration_seconds
            ).label('aggregated_value')
            order_column = 'aggregated_value'
            order_direction = desc
        elif aggregation == 'max':
            agg_expr = func.max(CallLevelData.call_duration_seconds).label('aggregated_value')
            order_column = 'aggregated_value'
            order_direction = desc
        elif aggregation == 'min':
            agg_expr = func.min(CallLevelData.call_duration_seconds).label('aggregated_value')
            order_column = 'aggregated_value'
            order_direction = asc
        elif aggregation == 'total':
            agg_expr = func.sum(CallLevelData.call_duration_seconds).label('aggregated_value')
            order_column = 'aggregated_value'
            order_direction = desc
        elif aggregation == 'count':
            agg_expr = func.count(CallLevelData.call_id).label('aggregated_value')
            order_column = 'aggregated_value'
            order_direction = desc
        else:  # average (default)
            agg_expr = func.avg(CallLevelData.call_duration_seconds).label('aggregated_value')
            order_column = 'aggregated_value'
            order_direction = desc

        agg_query = self.db.query(
            *group_columns,
            agg_expr,
            func.count(CallLevelData.call_id).label('call_count')
        )

        if hasattr(base_query, 'whereclause') and base_query.whereclause is not None:
            agg_query = agg_query.filter(base_query.whereclause)
        else:
            agg_query = agg_query.filter(
                CallLevelData.call_datetime >= start_date,
                CallLevelData.call_datetime < end_date + timedelta(days=1)
            )

        agg_query = agg_query.group_by(*group_columns)
        agg_query = agg_query.order_by(order_direction(text(order_column)))
        agg_query = agg_query.limit(limit)

        results = agg_query.all()
        logger.info(f"Aggregated query returned {len(results)} rows")

        aggregated_data = []
        for row in results:
            row_dict = {}
            for i, dim in enumerate(dimensions):
                if dim in dimension_column_map:
                    row_dict[dim] = row[i]
            row_dict['aggregated_value'] = round(float(row.aggregated_value), 2) if row.aggregated_value else 0
            row_dict['call_count'] = row.call_count
            aggregated_data.append(row_dict)

        if 'outcome' in dimensions:
            total_calls_in_results = sum(r['call_count'] for r in aggregated_data)
            for row_dict in aggregated_data:
                row_dict['percentage'] = round(row_dict['call_count'] / total_calls_in_results * 100, 2) if total_calls_in_results > 0 else 0

        return {
            'aggregation_type': aggregation,
            'dimensions': dimensions,
            'aggregated_data': aggregated_data,
            'total_groups': len(aggregated_data),
            'aggregation_description': f"{aggregation} of call_duration_seconds grouped by {', '.join(dimensions)}"
        }

    async def fetch_call_attribution_chain(
        self,
        campaign_ids: Optional[List[int]],
        start_date: date_type,
        end_date: date_type,
    ) -> List[Dict]:
        """Build full attribution chains: keyword → click → call → lead → admit."""
        try:
            from sqlalchemy import text as sa_text

            logger.info("Fetching call attribution chains")

            campaign_clause = " AND cld.campaign_id = ANY(:campaign_ids)" if campaign_ids else ""
            org_filter_cld = ""
            org_filter_crm = ""
            params = {
                "start_date": start_date,
                "end_date_exclusive": end_date + timedelta(days=1),
            }
            if campaign_ids:
                params["campaign_ids"] = campaign_ids
            if getattr(self, 'organization_id', None):
                org_filter_cld = " AND cld.organization_id = :org_id"
                org_filter_crm = " AND crm.organization_id = :org_id"
                params["org_id"] = self.organization_id

            query_str = (
                "SELECT"
                " cld.keyword,"
                " cld.searchterm,"
                " cld.landing_page_url,"
                " cld.campaign_id,"
                " COUNT(DISTINCT cld.call_id) AS total_calls,"
                " COUNT(DISTINCT crm.id) AS leads_from_calls,"
                " COUNT(DISTINCT CASE WHEN crm.vob_verified = true THEN crm.id END) AS vob_verified,"
                " COUNT(DISTINCT CASE WHEN crm.admitted = true THEN crm.id END) AS admitted,"
                " AVG(cld.call_duration_seconds) AS avg_call_duration"
                " FROM call_level_data cld"
                " LEFT JOIN crm_enhancement crm ON cld.gclid = crm.gclid AND crm.gclid IS NOT NULL"
                + org_filter_crm +
                " WHERE cld.call_datetime >= :start_date"
                " AND cld.call_datetime < :end_date_exclusive"
                " AND cld.gclid IS NOT NULL"
                + campaign_clause
                + org_filter_cld +
                " GROUP BY cld.keyword, cld.searchterm, cld.landing_page_url, cld.campaign_id"
                " ORDER BY admitted DESC, leads_from_calls DESC, total_calls DESC"
                " LIMIT 50"
            )
            rows = self.db.execute(sa_text(query_str), params).fetchall()

            results = []
            for row in rows:
                keyword, search_term, landing_page, cid, calls, leads, vob, admits, avg_dur = row
                results.append({
                    "keyword": keyword,
                    "search_term": search_term,
                    "landing_page_url": landing_page,
                    "campaign_id": cid,
                    "total_calls": calls,
                    "leads_from_calls": leads,
                    "vob_verified": vob or 0,
                    "admitted": admits or 0,
                    "avg_call_duration": round(float(avg_dur), 1) if avg_dur else 0,
                    "call_to_lead_rate": round(leads / calls * 100, 2) if calls else 0,
                    "lead_to_admit_rate": round((admits or 0) / leads * 100, 2) if leads else 0,
                })

            logger.info(f"Call attribution chains: {len(results)} keyword/search_term combinations")
            return results

        except Exception as e:
            logger.error(f"Error fetching call attribution chains: {e}")
            self.db.rollback()
            return []
