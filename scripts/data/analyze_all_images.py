#!/usr/bin/env python3
"""
Analyze All Ad Images with Claude Vision

This script runs Claude Vision analysis on all ad images in S3 and stores
the extracted visual features in the ml_image_features table.

Usage:
    python scripts/data/analyze_all_images.py

Environment variables required:
    - ANTHROPIC_API_KEY: Anthropic API key for Claude Vision
    - POSTGRES_SERVER, POSTGRES_USER, POSTGRES_PASSWORD, POSTGRES_DB, POSTGRES_PORT
    - AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, S3_BUCKET_NAME
"""

import os
import sys
import asyncio
import time
from datetime import datetime

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
import boto3
from botocore.config import Config

# Load environment variables
load_dotenv()

# Import our vision analyzer
from app.services.vision_analyzer import analyze_image_from_url, flatten_analysis_to_features

# Database Configuration
POSTGRES_SERVER = os.getenv("POSTGRES_SERVER")
POSTGRES_USER = os.getenv("POSTGRES_USER")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD")
POSTGRES_DB = os.getenv("POSTGRES_DB")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5432")

# S3 Configuration
S3_BUCKET_NAME = os.getenv("S3_META_ADS_BUCKET")
AWS_REGION = os.getenv("AWS_REGION", "us-east-1")


def get_db_engine():
    """Create database engine."""
    url = f"postgresql://{POSTGRES_USER}:{POSTGRES_PASSWORD}@{POSTGRES_SERVER}:{POSTGRES_PORT}/{POSTGRES_DB}"
    return create_engine(url)


def get_s3_client():
    """Create S3 client."""
    return boto3.client(
        's3',
        region_name=AWS_REGION,
        config=Config(signature_version='s3v4')
    )


def get_presigned_url(s3_client, bucket: str, key: str, expires_in: int = 3600) -> str:
    """Generate a presigned URL for an S3 object."""
    return s3_client.generate_presigned_url(
        'get_object',
        Params={'Bucket': bucket, 'Key': key},
        ExpiresIn=expires_in
    )


def get_all_images_to_analyze(engine) -> list:
    """
    Get all images from S3 that haven't been analyzed yet.
    Returns list of (account_id, image_hash, s3_key) tuples.

    S3 structure: images/{account_id}/{image_hash}.jpg
    """
    images = []
    s3_client = get_s3_client()

    # List all account folders in S3
    paginator = s3_client.get_paginator('list_objects_v2')

    # First, get all accounts - structure is images/{account_id}/
    result = s3_client.list_objects_v2(
        Bucket=S3_BUCKET_NAME,
        Prefix='images/',
        Delimiter='/'
    )

    account_prefixes = [p['Prefix'] for p in result.get('CommonPrefixes', [])]
    print(f"Found {len(account_prefixes)} accounts in S3")

    with engine.connect() as conn:
        # Get already analyzed image hashes
        result = conn.execute(text("SELECT image_hash FROM ml_image_features"))
        analyzed_hashes = {row[0] for row in result.fetchall()}
        print(f"Already analyzed: {len(analyzed_hashes)} images")

    for account_prefix in account_prefixes:
        # Extract account_id from prefix (e.g., 'images/1284034163491080/' -> '1284034163491080')
        account_id = account_prefix.rstrip('/').split('/')[-1]

        # List images in this account's folder
        for page in paginator.paginate(Bucket=S3_BUCKET_NAME, Prefix=account_prefix):
            for obj in page.get('Contents', []):
                key = obj['Key']
                # Skip if not an image
                if not key.lower().endswith(('.jpg', '.jpeg', '.png', '.gif', '.webp')):
                    continue

                # Extract image hash from key (filename without extension)
                filename = key.split('/')[-1]
                image_hash = filename.rsplit('.', 1)[0]

                # Skip if already analyzed
                if image_hash in analyzed_hashes:
                    continue

                images.append((account_id, image_hash, key))

    return images


async def analyze_and_store_image(engine, s3_client, account_id: str, image_hash: str, s3_key: str) -> bool:
    """
    Analyze a single image and store results in database.
    Returns True if successful, False otherwise.
    """
    try:
        # Generate presigned URL
        image_url = get_presigned_url(s3_client, S3_BUCKET_NAME, s3_key)

        # Analyze with Claude Vision
        result = await analyze_image_from_url(image_url)

        if not result.get("success"):
            print(f"    Analysis failed: {result.get('error', 'Unknown error')}")
            return False

        # Flatten analysis for database storage
        features = flatten_analysis_to_features(result)

        if not features:
            print(f"    No features extracted")
            return False

        # Store in database
        with engine.connect() as conn:
            # First check if entry exists (shouldn't, but just in case)
            existing = conn.execute(text("""
                SELECT id FROM ml_image_features
                WHERE account_id = :account_id AND image_hash = :image_hash
            """), {"account_id": account_id, "image_hash": image_hash}).fetchone()

            if existing:
                # Update existing
                conn.execute(text("""
                    UPDATE ml_image_features SET
                        dominant_colors = :dominant_colors,
                        color_temperature = :color_temperature,
                        contrast_level = :contrast_level,
                        brightness = :brightness,
                        has_people = :has_people,
                        people_count = :people_count,
                        has_faces = :has_faces,
                        face_count = :face_count,
                        emotions = :emotions,
                        demographics = :demographics,
                        has_text_overlay = :has_text_overlay,
                        text_amount = :text_amount,
                        text_readability = :text_readability,
                        text_content = :text_content,
                        main_subject = :main_subject,
                        objects_detected = :objects_detected,
                        scene_type = :scene_type,
                        image_style = :image_style,
                        image_quality = :image_quality,
                        mood = :mood,
                        visual_complexity = :visual_complexity,
                        layout_type = :layout_type,
                        focal_point = :focal_point,
                        whitespace_amount = :whitespace_amount,
                        has_logo = :has_logo,
                        logo_position = :logo_position,
                        brand_colors_present = :brand_colors_present,
                        raw_analysis = :raw_analysis,
                        analysis_model = :analysis_model,
                        analysis_confidence = :analysis_confidence,
                        analyzed_at = NOW(),
                        updated_at = NOW()
                    WHERE account_id = :account_id AND image_hash = :image_hash
                """), {**features, "account_id": account_id, "image_hash": image_hash})
            else:
                # Insert new
                conn.execute(text("""
                    INSERT INTO ml_image_features (
                        account_id, image_hash,
                        dominant_colors, color_temperature, contrast_level, brightness,
                        has_people, people_count, has_faces, face_count, emotions, demographics,
                        has_text_overlay, text_amount, text_readability, text_content,
                        main_subject, objects_detected, scene_type,
                        image_style, image_quality, mood, visual_complexity,
                        layout_type, focal_point, whitespace_amount,
                        has_logo, logo_position, brand_colors_present,
                        raw_analysis, analysis_model, analysis_confidence,
                        analyzed_at
                    ) VALUES (
                        :account_id, :image_hash,
                        :dominant_colors, :color_temperature, :contrast_level, :brightness,
                        :has_people, :people_count, :has_faces, :face_count, :emotions, :demographics,
                        :has_text_overlay, :text_amount, :text_readability, :text_content,
                        :main_subject, :objects_detected, :scene_type,
                        :image_style, :image_quality, :mood, :visual_complexity,
                        :layout_type, :focal_point, :whitespace_amount,
                        :has_logo, :logo_position, :brand_colors_present,
                        :raw_analysis, :analysis_model, :analysis_confidence,
                        NOW()
                    )
                """), {**features, "account_id": account_id, "image_hash": image_hash})

            conn.commit()

        return True

    except Exception as e:
        print(f"    Error: {e}")
        return False


async def main():
    """Main function to analyze all images."""
    print("=" * 70, flush=True)
    print("CLAUDE VISION AD IMAGE ANALYSIS", flush=True)
    print("=" * 70, flush=True)
    print(f"Started: {datetime.now().isoformat()}", flush=True)
    print(flush=True)

    # Check for required environment variables
    if not os.getenv("ANTHROPIC_API_KEY"):
        print("ERROR: ANTHROPIC_API_KEY not found in environment")
        return

    if not S3_BUCKET_NAME:
        print("ERROR: S3_BUCKET_NAME not found in environment")
        return

    engine = get_db_engine()
    s3_client = get_s3_client()

    # Get all images to analyze
    print("Scanning S3 for images to analyze...", flush=True)
    images = get_all_images_to_analyze(engine)

    print(f"Found {len(images)} images to analyze", flush=True)
    print(flush=True)

    if not images:
        print("All images already analyzed!", flush=True)
        return

    # Group by account for progress tracking
    by_account = {}
    for account_id, image_hash, s3_key in images:
        if account_id not in by_account:
            by_account[account_id] = []
        by_account[account_id].append((image_hash, s3_key))

    print(f"Images by account:", flush=True)
    for account_id, imgs in by_account.items():
        print(f"  {account_id}: {len(imgs)} images", flush=True)
    print(flush=True)

    # Process images
    total_success = 0
    total_errors = 0
    total_processed = 0

    for account_id, account_images in by_account.items():
        print(f"\n{'='*70}", flush=True)
        print(f"ACCOUNT: {account_id}", flush=True)
        print(f"{'='*70}", flush=True)

        for i, (image_hash, s3_key) in enumerate(account_images, 1):
            total_processed += 1
            print(f"\n[{total_processed}/{len(images)}] Analyzing: {image_hash[:30]}...", flush=True)

            success = await analyze_and_store_image(engine, s3_client, account_id, image_hash, s3_key)

            if success:
                total_success += 1
                print(f"    SUCCESS", flush=True)
            else:
                total_errors += 1

            # Rate limiting - Claude API has rate limits
            # Sleep between calls to avoid hitting limits
            # Adjust based on your API tier
            if total_processed % 5 == 0:
                print(f"\n    [Progress: {total_success} success, {total_errors} errors]", flush=True)
                time.sleep(2)  # Longer pause every 5 images
            else:
                time.sleep(0.5)  # Short pause between images

    # Final summary
    print(flush=True)
    print("=" * 70, flush=True)
    print("ANALYSIS COMPLETE", flush=True)
    print("=" * 70, flush=True)
    print(f"Total images processed: {total_processed}", flush=True)
    print(f"Successful: {total_success}", flush=True)
    print(f"Errors: {total_errors}", flush=True)
    print(f"Finished: {datetime.now().isoformat()}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
