#!/usr/bin/env python3
"""
Import leads from CSV files to the Power Dialer Leads database.

Usage:
    python scripts/import_csv_leads.py <csv_file> <sheet_name>

Example:
    python scripts/import_csv_leads.py "Clear Path Meta Leads - Flagler Addiction 12.2 (2).csv" "Flagler Addiction"
"""

import csv
import json
import os
import requests
import sys
from pathlib import Path

# Configuration
API_URL = os.getenv("API_BASE_URL", "https://api.clarionlabs.ai") + "/api/v1/power-dialer-leads/webhook/bulk"
API_KEY = "af67570a239bdb5fd0cb2e9730991ea4"
BATCH_SIZE = 50  # Send in batches to avoid timeouts


def read_csv_leads(csv_path: str, sheet_name: str) -> list[dict]:
    """Read leads from CSV and convert to webhook payload format."""
    leads = []

    with open(csv_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)

        for row in reader:
            # Skip test leads
            if '<test lead:' in row.get('full_name', ''):
                continue

            # Build the lead payload matching ZapierLeadPayload schema
            lead = {
                "sheet_name": sheet_name,
                "id": row.get('id', ''),
                "created_time": row.get('created_time', ''),
                "ad_id": row.get('ad_id', ''),
                "ad_name": row.get('ad_name', ''),
                "adset_id": row.get('adset_id', ''),
                "adset_name": row.get('adset_name', ''),
                "campaign_id": row.get('campaign_id', ''),
                "campaign_name": row.get('campaign_name', ''),
                "form_id": row.get('form_id', ''),
                "form_name": row.get('form_name', ''),
                "is_organic": row.get('is_organic', 'false'),
                "platform": row.get('platform', ''),
                "full_name": row.get('full_name', ''),
                "phone_number": row.get('phone_number', ''),
                "state": row.get('state', ''),
                "lead_status": row.get('lead_status', ''),
            }

            # Add form response fields (questions) as top-level keys
            # The lead_column_mapper extracts non-standard columns as form_responses
            for key, value in row.items():
                if key.endswith('?') and value:
                    # Keep the original key format - the mapper will clean it
                    lead[key] = value

            leads.append(lead)

    return leads


def import_leads(leads: list[dict]) -> dict:
    """Send leads to the bulk webhook endpoint."""
    headers = {
        "Content-Type": "application/json",
        "X-API-Key": API_KEY
    }

    total_created = 0
    total_duplicates = 0
    total_errors = []

    # Process in batches
    for i in range(0, len(leads), BATCH_SIZE):
        batch = leads[i:i + BATCH_SIZE]
        batch_num = (i // BATCH_SIZE) + 1
        total_batches = (len(leads) + BATCH_SIZE - 1) // BATCH_SIZE

        print(f"  Sending batch {batch_num}/{total_batches} ({len(batch)} leads)...")

        payload = {"leads": batch}

        try:
            response = requests.post(API_URL, json=payload, headers=headers, timeout=120)

            if response.status_code == 200:
                result = response.json()
                total_created += result.get('leads_created', 0)
                total_duplicates += result.get('duplicates_skipped', 0)
                if result.get('errors'):
                    total_errors.extend(result['errors'])
                print(f"    Created: {result.get('leads_created', 0)}, Duplicates: {result.get('duplicates_skipped', 0)}")
            else:
                print(f"    Error: {response.status_code} - {response.text[:200]}")
                total_errors.append(f"Batch {batch_num}: HTTP {response.status_code}")

        except Exception as e:
            print(f"    Exception: {e}")
            total_errors.append(f"Batch {batch_num}: {str(e)}")

    return {
        "created": total_created,
        "duplicates": total_duplicates,
        "errors": total_errors
    }


def main():
    if len(sys.argv) < 3:
        print("Usage: python scripts/import_csv_leads.py <csv_file> <sheet_name>")
        print("Example: python scripts/import_csv_leads.py 'file.csv' 'Flagler Addiction'")
        sys.exit(1)

    csv_path = sys.argv[1]
    sheet_name = sys.argv[2]

    if not Path(csv_path).exists():
        print(f"Error: File not found: {csv_path}")
        sys.exit(1)

    print(f"Reading leads from: {csv_path}")
    print(f"Sheet name: {sheet_name}")

    leads = read_csv_leads(csv_path, sheet_name)
    print(f"Found {len(leads)} leads (excluding test leads)")

    if not leads:
        print("No leads to import.")
        sys.exit(0)

    print(f"\nImporting to: {API_URL}")
    result = import_leads(leads)

    print(f"\n{'='*50}")
    print(f"IMPORT COMPLETE")
    print(f"{'='*50}")
    print(f"Created:    {result['created']}")
    print(f"Duplicates: {result['duplicates']}")
    print(f"Errors:     {len(result['errors'])}")

    if result['errors']:
        print(f"\nErrors:")
        for err in result['errors'][:10]:
            print(f"  - {err}")
        if len(result['errors']) > 10:
            print(f"  ... and {len(result['errors']) - 10} more")


if __name__ == "__main__":
    main()