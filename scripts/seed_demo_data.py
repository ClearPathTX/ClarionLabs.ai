"""
Seed / reset demo data for ClarionLabs.ai demo mode.

Usage:
    # Local (Docker)
    docker exec clearpath-backend python scripts/seed_demo_data.py

    # Reset (delete + re-seed)
    docker exec clearpath-backend python scripts/seed_demo_data.py --reset

    # Production (ECS one-off task — see CLAUDE.md for run-task pattern)
    # Override command: ["python", "scripts/seed_demo_data.py"]
"""
import argparse
import sys

from loguru import logger


def main():
    parser = argparse.ArgumentParser(description="Seed or reset demo data")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete all demo data then re-seed from scratch",
    )
    args = parser.parse_args()

    # Late imports so the script fails fast on --help
    from app.db.session import SessionLocal
    from app.services.demo_service import seed_all_demo_data, reset_demo_data

    db = SessionLocal()
    try:
        if args.reset:
            logger.info("Resetting demo data...")
            reset_demo_data(db)
            logger.info("Demo data reset complete")
        else:
            logger.info("Seeding demo data...")
            seed_all_demo_data(db)
            logger.info("Demo data seed complete")
    except Exception:
        logger.exception("Demo data operation failed")
        db.rollback()
        sys.exit(1)
    finally:
        db.close()


if __name__ == "__main__":
    main()
