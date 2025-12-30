"""
Quick script to check if we have demographic data in CallLevelData
"""
import sys
sys.path.append('/Users/bencastro/Documents/ClearPath/clearpath-ml-analytics')

from sqlalchemy import create_engine, text
from app.core.config import settings

engine = create_engine(settings.DATABASE_URI)

# Check demographic data availability
with engine.connect() as conn:
    # Count total calls
    total_calls = conn.execute(text("SELECT COUNT(*) FROM call_level_data")).scalar()
    print(f"Total calls: {total_calls}")

    # Count calls with age data
    calls_with_age = conn.execute(text("SELECT COUNT(*) FROM call_level_data WHERE caller_age IS NOT NULL")).scalar()
    print(f"Calls with age data: {calls_with_age} ({calls_with_age/total_calls*100:.1f}%)")

    # Count calls with gender data
    calls_with_gender = conn.execute(text("SELECT COUNT(*) FROM call_level_data WHERE caller_gender IS NOT NULL")).scalar()
    print(f"Calls with gender data: {calls_with_gender} ({calls_with_gender/total_calls*100:.1f}%)")

    # Count calls with state data
    calls_with_state = conn.execute(text("SELECT COUNT(*) FROM call_level_data WHERE state IS NOT NULL")).scalar()
    print(f"Calls with state data: {calls_with_state} ({calls_with_state/total_calls*100:.1f}%)")

    # Sample records
    print("\n=== SAMPLE DEMOGRAPHIC DATA ===")
    sample = conn.execute(text("""
        SELECT call_id, caller_age, caller_gender, state, city, call_outcome, call_duration_seconds
        FROM call_level_data
        WHERE caller_age IS NOT NULL OR caller_gender IS NOT NULL OR state IS NOT NULL
        LIMIT 10
    """)).fetchall()

    for row in sample:
        print(f"Call {row.call_id}: Age={row.caller_age}, Gender={row.caller_gender}, State={row.state}, City={row.city}, Outcome={row.call_outcome}")

    # Age distribution
    print("\n=== AGE DISTRIBUTION ===")
    age_dist = conn.execute(text("""
        SELECT caller_age, COUNT(*) as count
        FROM call_level_data
        WHERE caller_age IS NOT NULL
        GROUP BY caller_age
        ORDER BY caller_age
    """)).fetchall()

    for row in age_dist:
        print(f"Age {row.caller_age}: {row.count} calls")

    # Gender distribution
    print("\n=== GENDER DISTRIBUTION ===")
    gender_dist = conn.execute(text("""
        SELECT caller_gender, COUNT(*) as count
        FROM call_level_data
        WHERE caller_gender IS NOT NULL
        GROUP BY caller_gender
        ORDER BY count DESC
    """)).fetchall()

    for row in gender_dist:
        print(f"Gender {row.caller_gender}: {row.count} calls")

    # Top 10 states
    print("\n=== TOP 10 STATES ===")
    state_dist = conn.execute(text("""
        SELECT state, COUNT(*) as count
        FROM call_level_data
        WHERE state IS NOT NULL
        GROUP BY state
        ORDER BY count DESC
        LIMIT 10
    """)).fetchall()

    for row in state_dist:
        print(f"{row.state}: {row.count} calls")
