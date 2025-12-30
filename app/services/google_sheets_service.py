"""
Google Sheets Service for AI Outbound Calling System.

Handles reading leads from and writing updates back to Google Sheets.
Uses OAuth2 authentication for accessing user's sheets.

HIPAA Note: PHI is read from sheet but stored locally in our database.
"""

import logging
import re
import json
import os
from datetime import datetime
from typing import List, Dict, Any, Optional
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.core.config import settings
from app.models.outbound_call_schemas import (
    GoogleSheetLead,
    GoogleSheetUpdateRow,
    ColumnMapping,
)

logger = logging.getLogger(__name__)

# Google Sheets API scopes
SCOPES = ['https://www.googleapis.com/auth/spreadsheets']

# OAuth2 client credentials (from Google Cloud Console)
CLIENT_ID = '541491313666-v2kv1m8epb4bplspvic9m90jqk46e4qf.apps.googleusercontent.com'
CLIENT_SECRET = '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'


class GoogleSheetsService:
    """
    Service for interacting with Google Sheets.

    Provides methods for:
    - Reading pending leads from a sheet
    - Updating row status after calls
    - Batch updates for efficiency
    """

    def __init__(self, token_path: Optional[str] = None):
        """
        Initialize the Google Sheets service.

        Args:
            token_path: Path to OAuth token JSON file.
                       Defaults to google_sheets_token.json in project root
        """
        # Find the token file - check project root first
        if token_path:
            self._token_path = token_path
        else:
            # Try project root
            project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            self._token_path = os.path.join(project_root, 'google_sheets_token.json')

        self._service = None
        self._credentials = None

    def _get_service(self):
        """Get or create the Google Sheets API service."""
        if self._service is None:
            if not os.path.exists(self._token_path):
                raise ValueError(
                    f"Google Sheets OAuth token not found at {self._token_path}. "
                    "Run the OAuth flow to generate credentials."
                )

            # Load token from file
            with open(self._token_path, 'r') as f:
                token_data = json.load(f)

            self._credentials = Credentials(
                token=token_data.get('access_token'),
                refresh_token=token_data.get('refresh_token'),
                token_uri='https://oauth2.googleapis.com/token',
                client_id=CLIENT_ID,
                client_secret=CLIENT_SECRET,
                scopes=SCOPES
            )

            # Refresh token if expired
            if self._credentials.expired and self._credentials.refresh_token:
                self._credentials.refresh(Request())
                # Save refreshed token
                new_token_data = {
                    'access_token': self._credentials.token,
                    'refresh_token': self._credentials.refresh_token,
                    'token_uri': self._credentials.token_uri,
                    'client_id': self._credentials.client_id,
                    'client_secret': self._credentials.client_secret,
                }
                with open(self._token_path, 'w') as f:
                    json.dump(new_token_data, f)
                logger.info("Refreshed Google Sheets OAuth token")

            self._service = build('sheets', 'v4', credentials=self._credentials)

        return self._service

    def get_pending_leads(
        self,
        sheet_id: str,
        sheet_name: str = "Sheet1",
        column_mapping: Optional[ColumnMapping] = None,
        status_filter: Optional[List[str]] = None,
    ) -> List[GoogleSheetLead]:
        """
        Get pending leads from a Google Sheet.

        Args:
            sheet_id: The Google Sheet ID
            sheet_name: Name of the sheet tab (default: "Sheet1")
            column_mapping: Mapping of columns to field names
            status_filter: Only return leads with these statuses (None = pending/empty)

        Returns:
            List of GoogleSheetLead objects
        """
        mapping = column_mapping or ColumnMapping()
        service = self._get_service()

        try:
            # Get all data from the sheet
            range_name = f"{sheet_name}!A:Z"  # Adjust range as needed
            result = service.spreadsheets().values().get(
                spreadsheetId=sheet_id,
                range=range_name
            ).execute()

            values = result.get('values', [])

            if not values:
                logger.info(f"No data found in sheet {sheet_id}")
                return []

            # First row is headers
            headers = values[0]
            header_map = {h.strip().lower(): i for i, h in enumerate(headers)}

            # Get column indices
            def get_col_idx(col_name: str) -> Optional[int]:
                return header_map.get(col_name.strip().lower())

            phone_idx = get_col_idx(mapping.phone_column)
            name_idx = get_col_idx(mapping.name_column)
            email_idx = get_col_idx(mapping.email_column)
            status_idx = get_col_idx(mapping.status_column)
            attempts_idx = get_col_idx(mapping.attempts_column)
            last_call_idx = get_col_idx(mapping.last_call_column)
            next_call_idx = get_col_idx(mapping.next_call_column)
            outcome_idx = get_col_idx(mapping.outcome_column)
            notes_idx = get_col_idx(mapping.notes_column)
            campaign_idx = get_col_idx(mapping.campaign_column)
            facility_idx = get_col_idx(mapping.facility_column)

            if phone_idx is None:
                raise ValueError(
                    f"Phone column '{mapping.phone_column}' not found in sheet. "
                    f"Available columns: {list(headers)}"
                )

            leads = []

            # Process each row (skip header)
            for row_num, row in enumerate(values[1:], start=2):
                # Get cell value safely
                def get_cell(idx: Optional[int]) -> Optional[str]:
                    if idx is None or idx >= len(row):
                        return None
                    return row[idx].strip() if row[idx] else None

                phone = get_cell(phone_idx)
                if not phone:
                    continue

                # Clean phone number
                phone_digits = re.sub(r'\D', '', phone)
                if len(phone_digits) < 10:
                    logger.warning(f"Row {row_num}: Invalid phone '{phone}' - skipping")
                    continue

                status = get_cell(status_idx)

                # Filter by status
                if status_filter:
                    if status not in status_filter:
                        continue
                else:
                    # Default: only pending/new/empty status
                    if status and status.lower() not in ['', 'pending', 'new', 'retry']:
                        continue

                # Parse attempts
                attempts_str = get_cell(attempts_idx)
                attempts = 0
                if attempts_str:
                    try:
                        attempts = int(attempts_str)
                    except ValueError:
                        pass

                # Build raw data dict
                raw_data = {headers[i]: row[i] if i < len(row) else None for i in range(len(headers))}

                try:
                    lead = GoogleSheetLead(
                        row_number=row_num,
                        phone=phone_digits,
                        name=get_cell(name_idx),
                        email=get_cell(email_idx),
                        status=status,
                        attempts=attempts,
                        last_call=get_cell(last_call_idx),
                        next_call=get_cell(next_call_idx),
                        outcome=get_cell(outcome_idx),
                        notes=get_cell(notes_idx),
                        campaign=get_cell(campaign_idx),
                        facility=get_cell(facility_idx),
                        raw_data=raw_data,
                    )
                    leads.append(lead)
                except Exception as e:
                    logger.error(f"Row {row_num}: Error parsing lead: {e}")
                    continue

            logger.info(f"Found {len(leads)} pending leads in sheet {sheet_id}")
            return leads

        except HttpError as e:
            logger.error(f"Google Sheets API error: {e}")
            raise

    def update_row(
        self,
        sheet_id: str,
        sheet_name: str,
        row_update: GoogleSheetUpdateRow,
        column_mapping: Optional[ColumnMapping] = None,
    ) -> bool:
        """
        Update a single row in the Google Sheet.

        Args:
            sheet_id: The Google Sheet ID
            sheet_name: Name of the sheet tab
            row_update: Update data including row number
            column_mapping: Mapping of columns to field names

        Returns:
            True if successful
        """
        mapping = column_mapping or ColumnMapping()
        service = self._get_service()

        try:
            # First, get headers to find column indices
            header_range = f"{sheet_name}!1:1"
            result = service.spreadsheets().values().get(
                spreadsheetId=sheet_id,
                range=header_range
            ).execute()

            headers = result.get('values', [[]])[0]
            header_map = {h.strip().lower(): i for i, h in enumerate(headers)}

            # Helper to get column letter from index
            def col_letter(idx: int) -> str:
                result = ""
                while idx >= 0:
                    result = chr(65 + (idx % 26)) + result
                    idx = idx // 26 - 1
                return result

            # Build update data
            updates = []

            def add_update(col_name: str, value: Optional[str]):
                col_idx = header_map.get(col_name.strip().lower())
                if col_idx is not None and value is not None:
                    cell = f"{sheet_name}!{col_letter(col_idx)}{row_update.row_number}"
                    updates.append({
                        'range': cell,
                        'values': [[value]]
                    })

            if row_update.status is not None:
                add_update(mapping.status_column, row_update.status)
            if row_update.attempts is not None:
                add_update(mapping.attempts_column, str(row_update.attempts))
            if row_update.last_call is not None:
                add_update(mapping.last_call_column, row_update.last_call)
            if row_update.next_call is not None:
                add_update(mapping.next_call_column, row_update.next_call)
            if row_update.outcome is not None:
                add_update(mapping.outcome_column, row_update.outcome)
            if row_update.notes is not None:
                add_update(mapping.notes_column, row_update.notes)

            if not updates:
                logger.warning(f"No updates to apply for row {row_update.row_number}")
                return True

            # Batch update
            body = {
                'valueInputOption': 'RAW',
                'data': updates
            }

            service.spreadsheets().values().batchUpdate(
                spreadsheetId=sheet_id,
                body=body
            ).execute()

            logger.info(f"Updated row {row_update.row_number} in sheet {sheet_id}")
            return True

        except HttpError as e:
            logger.error(f"Google Sheets API error updating row: {e}")
            raise

    def batch_update_rows(
        self,
        sheet_id: str,
        sheet_name: str,
        row_updates: List[GoogleSheetUpdateRow],
        column_mapping: Optional[ColumnMapping] = None,
    ) -> int:
        """
        Update multiple rows in the Google Sheet efficiently.

        Args:
            sheet_id: The Google Sheet ID
            sheet_name: Name of the sheet tab
            row_updates: List of update data
            column_mapping: Mapping of columns to field names

        Returns:
            Number of rows successfully updated
        """
        if not row_updates:
            return 0

        mapping = column_mapping or ColumnMapping()
        service = self._get_service()

        try:
            # Get headers
            header_range = f"{sheet_name}!1:1"
            result = service.spreadsheets().values().get(
                spreadsheetId=sheet_id,
                range=header_range
            ).execute()

            headers = result.get('values', [[]])[0]
            header_map = {h.strip().lower(): i for i, h in enumerate(headers)}

            def col_letter(idx: int) -> str:
                result = ""
                while idx >= 0:
                    result = chr(65 + (idx % 26)) + result
                    idx = idx // 26 - 1
                return result

            # Build all updates
            all_updates = []

            for row_update in row_updates:
                def add_update(col_name: str, value: Optional[str]):
                    col_idx = header_map.get(col_name.strip().lower())
                    if col_idx is not None and value is not None:
                        cell = f"{sheet_name}!{col_letter(col_idx)}{row_update.row_number}"
                        all_updates.append({
                            'range': cell,
                            'values': [[value]]
                        })

                if row_update.status is not None:
                    add_update(mapping.status_column, row_update.status)
                if row_update.attempts is not None:
                    add_update(mapping.attempts_column, str(row_update.attempts))
                if row_update.last_call is not None:
                    add_update(mapping.last_call_column, row_update.last_call)
                if row_update.next_call is not None:
                    add_update(mapping.next_call_column, row_update.next_call)
                if row_update.outcome is not None:
                    add_update(mapping.outcome_column, row_update.outcome)
                if row_update.notes is not None:
                    add_update(mapping.notes_column, row_update.notes)

            if not all_updates:
                return 0

            # Batch update (API limit is 100,000 cells per request)
            body = {
                'valueInputOption': 'RAW',
                'data': all_updates
            }

            response = service.spreadsheets().values().batchUpdate(
                spreadsheetId=sheet_id,
                body=body
            ).execute()

            updated_count = response.get('totalUpdatedCells', 0)
            logger.info(f"Batch updated {len(row_updates)} rows ({updated_count} cells) in sheet {sheet_id}")
            return len(row_updates)

        except HttpError as e:
            logger.error(f"Google Sheets API error in batch update: {e}")
            raise

    def mark_lead_calling(
        self,
        sheet_id: str,
        sheet_name: str,
        row_number: int,
        attempt_count: int,
        column_mapping: Optional[ColumnMapping] = None,
    ) -> bool:
        """
        Mark a lead as currently being called.

        Args:
            sheet_id: The Google Sheet ID
            sheet_name: Name of the sheet tab
            row_number: Row number to update
            attempt_count: Current attempt number
            column_mapping: Mapping of columns to field names

        Returns:
            True if successful
        """
        update = GoogleSheetUpdateRow(
            row_number=row_number,
            status="calling",
            attempts=attempt_count,
            last_call=datetime.now().strftime("%Y-%m-%d %H:%M"),
        )
        return self.update_row(sheet_id, sheet_name, update, column_mapping)

    def mark_lead_completed(
        self,
        sheet_id: str,
        sheet_name: str,
        row_number: int,
        outcome: str,
        notes: Optional[str] = None,
        column_mapping: Optional[ColumnMapping] = None,
    ) -> bool:
        """
        Mark a lead as call completed with outcome.

        Args:
            sheet_id: The Google Sheet ID
            sheet_name: Name of the sheet tab
            row_number: Row number to update
            outcome: Call outcome (qualified, not_qualified, etc.)
            notes: Optional notes to add
            column_mapping: Mapping of columns to field names

        Returns:
            True if successful
        """
        # Map internal outcomes to user-friendly statuses
        status_map = {
            'qualified': 'Qualified',
            'not_qualified': 'Not Qualified',
            'transferred': 'Transferred',
            'voicemail': 'Voicemail',
            'no_answer': 'No Answer',
            'callback_requested': 'Callback',
            'wrong_number': 'Wrong Number',
            'do_not_call': 'Do Not Call',
            'max_attempts': 'Max Attempts',
        }

        status = status_map.get(outcome, outcome.replace('_', ' ').title())

        update = GoogleSheetUpdateRow(
            row_number=row_number,
            status=status,
            outcome=outcome,
            notes=notes,
        )
        return self.update_row(sheet_id, sheet_name, update, column_mapping)

    def mark_lead_retry(
        self,
        sheet_id: str,
        sheet_name: str,
        row_number: int,
        attempt_count: int,
        next_call_time: datetime,
        column_mapping: Optional[ColumnMapping] = None,
    ) -> bool:
        """
        Mark a lead for retry with next call time.

        Args:
            sheet_id: The Google Sheet ID
            sheet_name: Name of the sheet tab
            row_number: Row number to update
            attempt_count: Current attempt number
            next_call_time: When to call next
            column_mapping: Mapping of columns to field names

        Returns:
            True if successful
        """
        update = GoogleSheetUpdateRow(
            row_number=row_number,
            status="Retry Scheduled",
            attempts=attempt_count,
            next_call=next_call_time.strftime("%Y-%m-%d %H:%M"),
        )
        return self.update_row(sheet_id, sheet_name, update, column_mapping)


    def append_call_data(
        self,
        sheet_id: str,
        sheet_name: str,
        call_data: Dict[str, Any],
    ) -> bool:
        """
        Append a new row with call data to the Google Sheet.

        Args:
            sheet_id: The Google Sheet ID
            sheet_name: Name of the sheet tab
            call_data: Dictionary with call data to append

        Returns:
            True if successful
        """
        service = self._get_service()

        try:
            # Expected columns in order:
            # Timestamp | Phone | Name | Self/Loved One | Substance | Insurance Type |
            # Holder First | Holder Last | Insurance Co | Member ID | DOB | Status
            row = [
                call_data.get('timestamp', datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                call_data.get('phone', ''),
                call_data.get('caller_name', ''),
                call_data.get('self_or_loved_one', ''),
                call_data.get('substance', ''),
                call_data.get('insurance_type', ''),
                call_data.get('holder_first_name', ''),
                call_data.get('holder_last_name', ''),
                call_data.get('insurance_company', ''),
                call_data.get('member_id', ''),
                call_data.get('dob', ''),
                call_data.get('status', 'New'),
            ]

            body = {
                'values': [row]
            }

            service.spreadsheets().values().append(
                spreadsheetId=sheet_id,
                range=f"{sheet_name}!A:L",
                valueInputOption='RAW',
                insertDataOption='INSERT_ROWS',
                body=body
            ).execute()

            logger.info(f"Appended call data to sheet {sheet_id}")
            return True

        except HttpError as e:
            logger.error(f"Google Sheets API error appending data: {e}")
            return False


# Singleton instance
_sheets_service: Optional[GoogleSheetsService] = None


def get_sheets_service() -> GoogleSheetsService:
    """Get the singleton Google Sheets service instance."""
    global _sheets_service
    if _sheets_service is None:
        _sheets_service = GoogleSheetsService()
    return _sheets_service
