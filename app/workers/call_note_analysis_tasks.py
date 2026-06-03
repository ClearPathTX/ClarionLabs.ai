"""
Call Note Analysis Tasks - Automated Daily Analysis

Automatically analyzes call notes from Salesforce and detects barriers/patterns.
Runs daily to track changes in admission barriers and success factors.
"""

from celery import shared_task
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from datetime import datetime, timedelta
import json
import re
from loguru import logger

from app.core.config import settings

@shared_task(name="analyze_call_notes_daily")
def analyze_call_notes_daily():
    """
    Daily task: Analyze all call notes and detect patterns/barriers.
    Stores results for AI analyst and reporting.
    """
    try:
        db_url = settings.DATABASE_URL
        engine = create_engine(db_url)
        Session = sessionmaker(bind=engine)
        db = Session()
        
        logger.info("Starting daily call note analysis...")
        
        # Run the analysis
        result = _perform_call_note_analysis(db)
        
        # Store results
        _store_analysis_results(db, result)
        
        logger.info(f"✅ Daily analysis complete. Found {len(result['barriers'])} barriers")
        
        db.close()
        return {
            "status": "success",
            "barriers_found": len(result['barriers']),
            "timestamp": datetime.now().isoformat()
        }
        
    except Exception as e:
        logger.error(f"❌ Error in daily analysis: {str(e)}")
        return {"status": "error", "error": str(e)}


@shared_task(name="analyze_weekly_trends")
def analyze_weekly_trends():
    """
    Weekly task: Compare this week's barriers vs last week.
    Track if barriers are improving or worsening.
    """
    try:
        db_url = settings.DATABASE_URL
        engine = create_engine(db_url)
        Session = sessionmaker(bind=engine)
        db = Session()
        
        logger.info("Starting weekly trend analysis...")
        
        # Get this week's data
        this_week = _perform_call_note_analysis(db, days=7)
        
        # Get last week's data
        last_week = _perform_call_note_analysis(db, days=14, subtract_days=7)
        
        # Compare
        trends = _compare_barriers(this_week, last_week)
        
        logger.info(f"✅ Weekly trends: {trends}")
        
        db.close()
        return trends
        
    except Exception as e:
        logger.error(f"❌ Error in weekly trend analysis: {str(e)}")
        return {"status": "error", "error": str(e)}


def _perform_call_note_analysis(db, days=180, subtract_days=0):
    """
    Core analysis: Extract all patterns from call notes.
    """
    from sqlalchemy.orm import Session
    
    patterns = {
        # Substances
        'alcohol': r'\b(etoh|alcohol|drinking|drink)\b',
        'opioids': r'\b(opioid|opiate|heroin|fent|oxy)\b',
        'meth': r'\b(meth|methamphetamine)\b',
        'cocaine': r'\b(cocaine|coke|crack)\b',
        
        # Insurance
        'medicaid': r'\b(medicaid|medi-cal|state insurance|bcbs)\b',
        'private_insurance': r'\b(cigna|anthem|aetna|uhc|humana|ambetter)\b',
        'no_insurance': r'\b(no insurance|uninsured|self pay)\b',
        
        # Barriers
        'voicemail': r'\b(lvm|voicemail|no answer)\b',
        'not_interested': r'\b(not interest|hung up|no thanks)\b',
        'location': r'\b(too far|distance|location)\b',
        'family_involved': r'\b(mother|father|wife|husband|family|partner)\b',
    }
    
    # Get notes
    query = text(
        "SELECT call_note, admitted"
        " FROM crm_enhancement"
        " WHERE call_note IS NOT NULL"
        " AND call_note != ''"
        " AND lead_created_at >= NOW() - :days_interval * INTERVAL '1 day'"
    )
    params = {"days_interval": days}

    if subtract_days > 0:
        query = text(
            "SELECT call_note, admitted"
            " FROM crm_enhancement"
            " WHERE call_note IS NOT NULL"
            " AND call_note != ''"
            " AND lead_created_at >= NOW() - :total_days * INTERVAL '1 day'"
            " AND lead_created_at < NOW() - :subtract_days * INTERVAL '1 day'"
        )
        params = {"total_days": subtract_days + days, "subtract_days": subtract_days}

    result = db.execute(query, params)
    notes = result.fetchall()
    
    # Analyze patterns
    pattern_counts = {}
    pattern_admitted = {}
    
    for note_text, admitted in notes:
        if not note_text:
            continue
        
        note_lower = note_text.lower()
        
        for pattern_name, regex in patterns.items():
            if re.search(regex, note_lower):
                if pattern_name not in pattern_counts:
                    pattern_counts[pattern_name] = 0
                    pattern_admitted[pattern_name] = 0
                
                pattern_counts[pattern_name] += 1
                if admitted:
                    pattern_admitted[pattern_name] += 1
    
    # Identify barriers (low admission rate)
    barriers = []
    for pattern_name, count in pattern_counts.items():
        admitted = pattern_admitted[pattern_name]
        admission_rate = (admitted / count * 100) if count > 0 else 0
        
        if admission_rate < 5 and count >= 50:  # Significant barrier
            barriers.append({
                'pattern': pattern_name,
                'count': count,
                'admitted': admitted,
                'admission_rate': round(admission_rate, 1),
                'severity': 'CRITICAL' if admission_rate < 1 else 'HIGH' if admission_rate < 3 else 'MEDIUM'
            })
    
    # Sort by severity
    barriers.sort(key=lambda x: x['admission_rate'])
    
    return {
        'timestamp': datetime.now().isoformat(),
        'days_analyzed': days,
        'total_notes': len(notes),
        'patterns': pattern_counts,
        'barriers': barriers,
        'top_barrier': barriers[0] if barriers else None
    }


def _compare_barriers(this_week, last_week):
    """
    Compare barriers between two weeks to detect trends.
    """
    trends = {
        'improving': [],
        'worsening': [],
        'new': [],
        'resolved': []
    }
    
    this_barriers = {b['pattern']: b['admission_rate'] for b in this_week['barriers']}
    last_barriers = {b['pattern']: b['admission_rate'] for b in last_week['barriers']}
    
    # Find improvements
    for pattern, rate in this_barriers.items():
        if pattern in last_barriers:
            if rate > last_barriers[pattern]:  # Higher admission rate = better
                trends['improving'].append({
                    'pattern': pattern,
                    'improvement': round(rate - last_barriers[pattern], 1),
                    'previous_rate': last_barriers[pattern],
                    'current_rate': rate
                })
            elif rate < last_barriers[pattern]:
                trends['worsening'].append({
                    'pattern': pattern,
                    'decline': round(last_barriers[pattern] - rate, 1),
                    'previous_rate': last_barriers[pattern],
                    'current_rate': rate
                })
        else:
            trends['new'].append({'pattern': pattern, 'rate': rate})
    
    # Find resolved
    for pattern in last_barriers.keys():
        if pattern not in this_barriers:
            trends['resolved'].append({'pattern': pattern})
    
    return trends


def _store_analysis_results(db, result):
    """
    Store analysis results for tracking and dashboard.
    Creates a simple JSON log for now.
    """
    timestamp = datetime.now().isoformat()
    
    logger.info(f"Analysis Results ({timestamp}):")
    logger.info(f"  Total notes analyzed: {result['total_notes']}")
    logger.info(f"  Patterns detected: {len(result['patterns'])}")
    logger.info(f"  Barriers identified: {len(result['barriers'])}")
    
    if result['top_barrier']:
        top = result['top_barrier']
        logger.warning(f"  🚨 TOP BARRIER: {top['pattern']} ({top['admission_rate']}% admission rate)")


# Schedule these tasks in celery_beat config
CELERY_BEAT_SCHEDULE = {
    'analyze-call-notes-daily': {
        'task': 'analyze_call_notes_daily',
        'schedule': {'minute': 0, 'hour': 2},  # 2 AM daily
    },
    'analyze-weekly-trends': {
        'task': 'analyze_weekly_trends',
        'schedule': {'minute': 0, 'hour': 3, 'day_of_week': 1},  # Monday 3 AM
    }
}
