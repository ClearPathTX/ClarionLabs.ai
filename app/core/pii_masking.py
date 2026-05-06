"""
PII/PHI masking utilities for application logs.

HIPAA requires that PII/PHI not appear in plaintext in logs.
Use these functions when logging any user-identifiable data.

Usage:
    from app.core.pii_masking import mask_phone, mask_email, mask_name

    logger.info(f"Calling lead {mask_phone(phone_number)}")
    logger.info(f"User login: {mask_email(email)}")
"""


def mask_phone(phone: str) -> str:
    """Mask phone number, showing only last 4 digits. '***-***-1234'"""
    if not phone:
        return "***"
    digits = "".join(c for c in phone if c.isdigit())
    if len(digits) <= 4:
        return "***"
    return f"***-***-{digits[-4:]}"


def mask_email(email: str) -> str:
    """Mask email, showing first char + domain. 'j***@example.com'"""
    if not email or "@" not in email:
        return "***@***"
    local, domain = email.split("@", 1)
    if not local:
        return f"***@{domain}"
    return f"{local[0]}***@{domain}"


def mask_name(name: str) -> str:
    """Mask name, showing first char of each word. 'J*** S***'"""
    if not name:
        return "***"
    parts = name.split()
    masked = []
    for part in parts:
        if part:
            masked.append(f"{part[0]}***")
        else:
            masked.append("***")
    return " ".join(masked)


def mask_ssn(ssn: str) -> str:
    """Fully mask SSN. Always returns '***'."""
    return "***"


def mask_dob(dob) -> str:
    """Mask date of birth, showing only day. '****-**-15'"""
    if not dob:
        return "***"
    dob_str = str(dob)
    # Handle YYYY-MM-DD format
    if len(dob_str) >= 10 and dob_str[4] == "-":
        return f"****-**-{dob_str[8:10]}"
    return "***"


def mask_member_id(member_id: str) -> str:
    """Mask insurance member/subscriber ID, showing only last 4 chars. '***1234'

    Insurance member IDs are PHI under HIPAA — they're enough on their own to
    re-identify a patient through a payer's system. Keep the last 4 chars so
    log lines remain useful for correlating to a specific request.
    """
    if not member_id:
        return "***"
    s = str(member_id).strip()
    if len(s) <= 4:
        return "***"
    return f"***{s[-4:]}"
