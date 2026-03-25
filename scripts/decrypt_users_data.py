"""
Decrypt User table PII fields.

Reverses the encryption applied by encrypt_users_prospects_data.py.
Decrypts: email, full_name, first_name, last_name, facility_name,
          facility_address, facility_phone, facility_tax_id.
Also NULLs out email_hash (no longer used for lookups).

Run via ECS one-off task or Docker:
    docker exec clearpath-backend python scripts/decrypt_users_data.py
"""
import sys
import os

# Ensure the app package is importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.pii_encryption import decrypt_pii, is_pii_encrypted
from app.db.session import engine

from sqlalchemy import text

ENCRYPTED_FIELDS = [
    "email", "full_name", "first_name", "last_name",
    "facility_name", "facility_address", "facility_phone", "facility_tax_id",
]

BATCH_SIZE = 100


def main():
    with engine.connect() as conn:
        # Get total count
        total = conn.execute(text("SELECT COUNT(*) FROM users")).scalar()
        print(f"Total users: {total}")

        # Fetch all users
        rows = conn.execute(
            text(f"SELECT id, {', '.join(ENCRYPTED_FIELDS)} FROM users ORDER BY id")
        ).fetchall()

        updated = 0
        skipped = 0

        for row in rows:
            user_id = row[0]
            updates = {}

            for i, field in enumerate(ENCRYPTED_FIELDS):
                value = row[i + 1]
                if value and is_pii_encrypted(value):
                    decrypted = decrypt_pii(value)
                    if decrypted != value:
                        # Lowercase email for consistency
                        if field == "email":
                            decrypted = decrypted.strip().lower()
                        updates[field] = decrypted

            if updates:
                # Also NULL out email_hash
                set_clauses = ", ".join(f"{k} = :{k}" for k in updates)
                set_clauses += ", email_hash = NULL"
                updates["uid"] = user_id
                conn.execute(
                    text(f"UPDATE users SET {set_clauses} WHERE id = :uid"),
                    updates,
                )
                updated += 1
                if updated % 50 == 0:
                    conn.commit()
                    print(f"  Decrypted {updated} users so far...")
            else:
                # Still NULL out email_hash for non-encrypted users
                conn.execute(
                    text("UPDATE users SET email_hash = NULL WHERE id = :uid"),
                    {"uid": user_id},
                )
                skipped += 1

        conn.commit()
        print(f"\nDone. Decrypted: {updated}, Already plaintext: {skipped}, Total: {total}")


if __name__ == "__main__":
    main()
