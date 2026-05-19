"""
Insurance Name Normalizer for B.E.N.

Maps free-text insurance names (from intake forms, spreadsheets, CRM exports)
to canonical payer names and known Stedi trading partner IDs.

Handles 70+ common variants of payer names including:
- All BCBS state plan variants
- Case-insensitive matching
- Partial/fuzzy matching for common typos
"""
import re
from dataclasses import dataclass
from typing import Optional, Tuple
from loguru import logger


@dataclass
class NormalizedPayer:
    canonical_name: Optional[str]     # Official payer display name
    stedi_payer_id: Optional[str]     # Known Stedi trading partner ID (if available)
    search_query: Optional[str]       # Query to use with SmartPayerService if no hardcoded ID
    state_hint: Optional[str]         # 2-letter state hint (e.g., "FL" for Florida Blue)
    is_commercial: bool = True        # False for Medicaid, self-pay, unknown
    confidence: int = 100             # 0-100 confidence in normalization


# Map: normalized_input -> (canonical_name, stedi_payer_id, search_query, state_hint, is_commercial)
# stedi_payer_id is None when we need to use SmartPayerService to look it up
_EXACT_MAP: dict[str, Tuple[Optional[str], Optional[str], Optional[str], Optional[str], bool]] = {
    # =========================================================================
    # AETNA
    # =========================================================================
    "aetna":                              ("Aetna", "HPQRS", "aetna", None, True),
    "aetna inc":                          ("Aetna", "HPQRS", "aetna", None, True),

    # =========================================================================
    # CIGNA
    # =========================================================================
    "cigna":                              ("Cigna Health Life Insurance Company", "HGJLR", "cigna", None, True),
    "cigna health":                       ("Cigna Health Life Insurance Company", "HGJLR", "cigna", None, True),
    "chlic":                              ("Cigna Health Life Insurance Company", "HGJLR", "cigna", None, True),
    "cigna health life insurance":        ("Cigna Health Life Insurance Company", "HGJLR", "cigna", None, True),
    "cigna health life insurance company":("Cigna Health Life Insurance Company", "HGJLR", "cigna", None, True),

    # =========================================================================
    # UNITEDHEALTH / UHC / UMR
    # =========================================================================
    "united healthcare":                  ("UnitedHealthcare", "KMQTZ", "united", None, True),
    "united health care":                 ("UnitedHealthcare", "KMQTZ", "united", None, True),
    "unitedhealthcare":                   ("UnitedHealthcare", "KMQTZ", "united", None, True),
    "uhc":                                ("UnitedHealthcare", "KMQTZ", "united", None, True),
    "unitedhealth care":                  ("UnitedHealthcare", "KMQTZ", "united", None, True),
    "umr":                                ("UMR (UnitedHealthcare)", "UWTOI", "UMR", None, True),

    # =========================================================================
    # HUMANA
    # =========================================================================
    "humana":                             ("Humana", "UYORK", "humana", None, True),

    # =========================================================================
    # ANTHEM (generic and state-specific)
    # =========================================================================
    "anthem":                             ("Anthem", None, "anthem", None, True),
    "anthem bcbs":                        ("Anthem BCBS", None, "anthem", None, True),
    "anthem blue cross":                  ("Anthem Blue Cross", "LAESW", "anthem blue cross", "CA", True),
    "anthem blue cross of california":    ("Anthem Blue Cross of California", "LAESW", "anthem california", "CA", True),
    "anthem bcbs of california":          ("Anthem Blue Cross of California", "LAESW", "anthem california", "CA", True),
    "anthem bcbs of ca":                  ("Anthem Blue Cross of California", "LAESW", "anthem california", "CA", True),
    "anthem bcbs of ohio":                ("Anthem BCBS of Ohio", "RVDFM", "anthem ohio", "OH", True),
    "anthem of ohio":                     ("Anthem BCBS of Ohio", "RVDFM", "anthem ohio", "OH", True),
    "anthem bcbs of georgia":             ("Anthem BCBS of Georgia", "VDCLI", "anthem georgia", "GA", True),
    "anthem bcbs of ga":                  ("Anthem BCBS of Georgia", "VDCLI", "anthem georgia", "GA", True),
    "anthem bcbs of wisconsin":           ("Anthem BCBS of Wisconsin", "VLFZU", "anthem wisconsin", "WI", True),
    "anthem bcbs of colorado":            ("Anthem BCBS of Colorado", None, "anthem colorado", "CO", True),
    "anthem bcbs of indiana":             ("Anthem BCBS of Indiana", "VIVLO", "anthem indiana", "IN", True),
    "anthem bcbs of virginia":            ("Anthem BCBS of Virginia", None, "anthem virginia", "VA", True),
    "anthem bcbs of kentucky":            ("Anthem BCBS of Kentucky", None, "anthem kentucky", "KY", True),

    # =========================================================================
    # FLORIDA BLUE / BCBS FL
    # =========================================================================
    "florida blue":                       ("Florida Blue (BCBS of Florida)", "ULXRI", "florida blue", "FL", True),
    "fl blue":                            ("Florida Blue (BCBS of Florida)", "ULXRI", "florida blue", "FL", True),
    "bcbs fl":                            ("Florida Blue (BCBS of Florida)", "ULXRI", "florida blue", "FL", True),
    "bcbs of florida":                    ("Florida Blue (BCBS of Florida)", "ULXRI", "florida blue", "FL", True),
    "blue cross blue shield of florida":  ("Florida Blue (BCBS of Florida)", "ULXRI", "florida blue", "FL", True),

    # =========================================================================
    # BLUE SHIELD OF CALIFORNIA
    # =========================================================================
    "blue shield of california":          ("Blue Shield of California", "TAUOB", "blue shield california", "CA", True),
    "blue shield of ca":                  ("Blue Shield of California", "TAUOB", "blue shield california", "CA", True),
    "blue shield ca":                     ("Blue Shield of California", "TAUOB", "blue shield california", "CA", True),
    "bcbs ca":                            ("Blue Shield of California", "TAUOB", "blue shield california", "CA", True),
    "cover california / blue shield of california": ("Blue Shield of California", "TAUOB", "blue shield california", "CA", True),

    # =========================================================================
    # STATE-SPECIFIC BCBS PLANS
    # =========================================================================
    "bcbs of michigan":                   ("Blue Cross Blue Shield of Michigan", "SPWHX", "blue cross michigan", "MI", True),
    "blue cross blue shield of michigan": ("Blue Cross Blue Shield of Michigan", "SPWHX", "blue cross michigan", "MI", True),
    "bcbs of tx":                         ("Blue Cross Blue Shield of Texas", "QDTRP", "blue cross texas", "TX", True),
    "bcbs of texas":                      ("Blue Cross Blue Shield of Texas", "QDTRP", "blue cross texas", "TX", True),
    "blue cross blue shield of texas":    ("Blue Cross Blue Shield of Texas", "QDTRP", "blue cross texas", "TX", True),
    "bcbs of illinois":                   ("Blue Cross Blue Shield of Illinois", "DTQAZ", "blue cross illinois", "IL", True),
    "bcbs of il":                         ("Blue Cross Blue Shield of Illinois", "DTQAZ", "blue cross illinois", "IL", True),
    "blue cross blue shield of illinois": ("Blue Cross Blue Shield of Illinois", "DTQAZ", "blue cross illinois", "IL", True),
    "bcbs of illinois (choice hdhp union - ga select net)": ("Blue Cross Blue Shield of Illinois", "DTQAZ", "blue cross illinois", "IL", True),
    "bcbs of ms":                         ("Blue Cross Blue Shield of Mississippi", "AGBDX", "blue cross mississippi", "MS", True),
    "bcbs of mississippi":                ("Blue Cross Blue Shield of Mississippi", "AGBDX", "blue cross mississippi", "MS", True),
    "bcbs hi (cobra)":                    ("HMSA (Hawaii Medical Service Association)", None, "hmsa hawaii", "HI", True),
    "hmsa":                               ("HMSA (Hawaii Medical Service Association)", None, "hmsa hawaii", "HI", True),
    "blue cross blue shield of georgia":  ("Blue Cross Blue Shield of Georgia", "VDCLI", "blue cross georgia", "GA", True),
    "blue cross blue shield of al":       ("Blue Cross Blue Shield of Alabama", "DCIYM", "blue cross alabama", "AL", True),
    "blue cross blue shield of alabama":  ("Blue Cross Blue Shield of Alabama", "DCIYM", "blue cross alabama", "AL", True),
    "blue cross blue shield of south carolina": ("Blue Cross Blue Shield of South Carolina", "NYNYD", "blue cross south carolina", "SC", True),
    "peba bcbs state plan":               ("Blue Cross Blue Shield of South Carolina", "NYNYD", "blue cross south carolina", "SC", True),
    "blue cross blue shield of north carolina": ("Blue Cross Blue Shield of North Carolina", "UPICO", "blue cross north carolina", "NC", True),
    "blue cross blue shield of massachusetts": ("Blue Cross Blue Shield of Massachusetts", "EWDCI", "blue cross massachusetts", "MA", True),
    "bcbs of ma":                         ("Blue Cross Blue Shield of Massachusetts", "EWDCI", "blue cross massachusetts", "MA", True),
    "bcbs of massachusetts":              ("Blue Cross Blue Shield of Massachusetts", "EWDCI", "blue cross massachusetts", "MA", True),
    "blue cross of idaho":                ("Blue Cross of Idaho", "HAOYV", "blue cross idaho", "ID", True),
    "empire bcbs of new york":            ("Empire BlueCross BlueShield (New York)", "OLQXL", "empire blue cross new york", "NY", True),
    "wellmark bcbs":                      ("Wellmark Blue Cross Blue Shield", "PYJGI", "wellmark", "IA", True),
    "carefirst bcbs of maryland":         ("CareFirst BlueCross BlueShield", "OUVRH", "carefirst", "MD", True),
    "carefirst bcbs":                     ("CareFirst BlueCross BlueShield", "OUVRH", "carefirst", "MD", True),
    "highmark":                           ("Highmark Blue Cross Blue Shield", "SRICT", "highmark", "PA", True),
    "highmark blue shield":               ("Highmark Blue Cross Blue Shield", "SRICT", "highmark", "PA", True),
    "highmark bcbs":                      ("Highmark Blue Cross Blue Shield", "SRICT", "highmark", "PA", True),
    "independence blue cross":            ("Independence Blue Cross", "DACBS", "independence blue cross", "PA", True),
    "capital blue cross":                 ("Capital BlueCross (Pennsylvania)", None, "capital blue cross", "PA", True),
    "horizon bcbs":                       ("Horizon Blue Cross Blue Shield of New Jersey", None, "horizon blue cross", "NJ", True),
    "bcbs of new jersey":                 ("Horizon Blue Cross Blue Shield of New Jersey", None, "horizon blue cross", "NJ", True),
    "bcbs of mo":                         ("Blue Cross Blue Shield of Missouri", None, "blue cross missouri", "MO", True),
    "bcbs of missouri":                   ("Blue Cross Blue Shield of Missouri", None, "blue cross missouri", "MO", True),
    "bcbs of mn":                         ("Blue Cross Blue Shield of Minnesota", None, "blue cross minnesota", "MN", True),
    "bcbs of minnesota":                  ("Blue Cross Blue Shield of Minnesota", None, "blue cross minnesota", "MN", True),
    "premera":                            ("Premera Blue Cross", "BSNZF", "premera blue cross", "WA", True),
    "premera blue cross":                 ("Premera Blue Cross", "BSNZF", "premera blue cross", "WA", True),
    "regence":                            ("Regence BlueCross BlueShield", "LSJBA", "regence", "OR", True),

    # =========================================================================
    # GENERIC BCBS (no state info — requires state to identify specific plan)
    # =========================================================================
    "blue cross blue shield":             ("Blue Cross Blue Shield", None, "blue cross blue shield", None, True),
    "bcbs":                               ("Blue Cross Blue Shield", None, "blue cross blue shield", None, True),
    "bluecross blueshield":               ("Blue Cross Blue Shield", None, "blue cross blue shield", None, True),
    "blue cross":                         ("Blue Cross Blue Shield", None, "blue cross", None, True),

    # =========================================================================
    # HEALTH NET
    # =========================================================================
    "healthnet":                          ("Health Net", "PHRMB", "health net", None, True),
    "health net":                         ("Health Net", "PHRMB", "health net", None, True),

    # =========================================================================
    # MODA HEALTH
    # =========================================================================
    "moda health":                        ("Moda Health", None, "moda health", None, True),
    "moda":                               ("Moda Health", None, "moda health", None, True),

    # =========================================================================
    # GEHA
    # =========================================================================
    "geha":                               ("GEHA (Government Employees Health Association)", "UWTOI", "geha", None, True),
    "geha federal":                       ("GEHA (Government Employees Health Association)", "UWTOI", "geha", None, True),

    # =========================================================================
    # TRICARE / MILITARY
    # =========================================================================
    "tricare west":                       ("TRICARE West", None, "tricare", None, True),
    "tricare east":                       ("TRICARE East", None, "tricare east", None, True),
    "tricare":                            ("TRICARE", None, "tricare", None, True),
    "champva":                            ("CHAMPVA", None, "champva", None, True),

    # =========================================================================
    # KAISER
    # =========================================================================
    "kaiser":                             ("Kaiser Permanente", None, "kaiser", None, True),
    "kaiser permanente":                  ("Kaiser Permanente", None, "kaiser", None, True),

    # =========================================================================
    # AMBETTER (Centene marketplace brand)
    # Ambetter resolves to the Centene Medical trading partner on Stedi (IMJGY)
    # across all states. State hint is preserved but search_query stays "ambetter"
    # — including state names in the query (e.g. "ambetter florida") causes
    # Stedi to return Florida Blue as top match instead of Ambetter.
    # =========================================================================
    "ambetter":                           ("Ambetter", "IMJGY", "ambetter", None, True),
    "ambetter health":                    ("Ambetter", "IMJGY", "ambetter", None, True),
    "ambetter from superior healthplan":  ("Ambetter from Superior HealthPlan", "IMJGY", "ambetter", "TX", True),
    "ambetter superior":                  ("Ambetter from Superior HealthPlan", "IMJGY", "ambetter", "TX", True),
    "ambetter of tennessee":              ("Ambetter of Tennessee", "IMJGY", "ambetter", "TN", True),
    "ambetter of north carolina":         ("Ambetter of North Carolina", "IMJGY", "ambetter", "NC", True),
    "ambetter of georgia":                ("Ambetter of Georgia", "IMJGY", "ambetter", "GA", True),
    "ambetter of florida":                ("Ambetter from Sunshine Health", "IMJGY", "ambetter", "FL", True),
    "ambetter sunshine health":           ("Ambetter from Sunshine Health", "IMJGY", "ambetter", "FL", True),
    "ambetter from sunshine health":      ("Ambetter from Sunshine Health", "IMJGY", "ambetter", "FL", True),
    "ambetter of arizona":                ("Ambetter from Arizona Complete Health", "IMJGY", "ambetter", "AZ", True),
    "ambetter of california":             ("Ambetter of California", "IMJGY", "ambetter", "CA", True),
    "ambetter of ohio":                   ("Ambetter of Ohio", "IMJGY", "ambetter", "OH", True),
    "ambetter of indiana":                ("Ambetter from MHS Indiana", "IMJGY", "ambetter", "IN", True),
    "ambetter of illinois":               ("Ambetter from Illinicare Health", "IMJGY", "ambetter", "IL", True),
    "ambetter of missouri":               ("Ambetter from Home State Health", "IMJGY", "ambetter", "MO", True),
    "ambetter of washington":             ("Ambetter of Washington", "IMJGY", "ambetter", "WA", True),

    # =========================================================================
    # MOLINA / CENTENE / MEDICAID MANAGED CARE
    # =========================================================================
    "molina":                             (None, None, None, None, False),
    "molina healthcare":                  (None, None, None, None, False),
    "centene":                            (None, None, None, None, False),
    "wellcare":                           (None, None, None, None, False),
    "healthy blue (medicaid)":            (None, None, None, None, False),
    "medicaid":                           (None, None, None, None, False),
    "medicare":                           (None, None, None, None, False),

    # =========================================================================
    # NOT VERIFIABLE VIA STEDI
    # =========================================================================
    "employer/job":                       (None, None, None, None, False),
    "family member/spouse":               (None, None, None, None, False),
    "out of pocket":                      (None, None, None, None, False),
    "self pay":                           (None, None, None, None, False),
    "self-pay":                           (None, None, None, None, False),
    "uninsured":                          (None, None, None, None, False),
    "tribal insurance":                   (None, None, None, None, False),
    "none":                               (None, None, None, None, False),
}


def normalize_insurance(raw_name: str, state_hint: Optional[str] = None) -> NormalizedPayer:
    """
    Normalize a free-text insurance name to a canonical payer + Stedi ID.

    Args:
        raw_name: Raw insurance string from intake form or spreadsheet
        state_hint: Patient's state (2-letter) to disambiguate BCBS plans

    Returns:
        NormalizedPayer with canonical_name, stedi_payer_id, search_query, state_hint
    """
    if not raw_name or not raw_name.strip():
        return NormalizedPayer(
            canonical_name=None,
            stedi_payer_id=None,
            search_query=None,
            state_hint=None,
            is_commercial=False,
            confidence=0,
        )

    normalized_key = raw_name.strip().lower()

    # Collapse "and" / "&" connectors so payer names normalize consistently
    # regardless of which form the source used. Stedi's 271 returns
    # "BLUE CROSS AND BLUE SHIELD OF TEXAS"; our _EXACT_MAP key is
    # "blue cross blue shield of texas". Without this fold, "AND" prevents
    # the state-specific match and the name collapses to the generic
    # "Blue Cross Blue Shield" — which then gets replaced by whatever
    # subsequent payer-name overwrite logic decides, losing the state
    # identity the rep actually entered.
    normalized_key = re.sub(r"\s+(and|&)\s+", " ", normalized_key)
    # Collapse multiple spaces from the substitution
    normalized_key = re.sub(r"\s+", " ", normalized_key).strip()

    # 1. Exact match
    if normalized_key in _EXACT_MAP:
        canonical, stedi_id, search_q, detected_state, is_commercial = _EXACT_MAP[normalized_key]
        resolved_state = detected_state or state_hint
        logger.debug(f"Insurance exact match: '{raw_name}' → '{canonical}' (id={stedi_id})")
        return NormalizedPayer(
            canonical_name=canonical,
            stedi_payer_id=stedi_id,
            search_query=search_q,
            state_hint=resolved_state,
            is_commercial=is_commercial,
            confidence=100,
        )

    # 2. Prefix match for long strings that contain extra words
    for key, (canonical, stedi_id, search_q, detected_state, is_commercial) in _EXACT_MAP.items():
        if len(key) >= 4 and (normalized_key.startswith(key) or normalized_key.endswith(key)):
            resolved_state = detected_state or state_hint
            logger.debug(f"Insurance prefix/suffix match: '{raw_name}' → '{canonical}'")
            return NormalizedPayer(
                canonical_name=canonical,
                stedi_payer_id=stedi_id,
                search_query=search_q,
                state_hint=resolved_state,
                is_commercial=is_commercial,
                confidence=85,
            )

    # 3. Substring match — find longest matching key inside the input
    best_key = None
    best_len = 0
    for key in _EXACT_MAP:
        if len(key) >= 4 and key in normalized_key and len(key) > best_len:
            best_key = key
            best_len = len(key)

    if best_key:
        canonical, stedi_id, search_q, detected_state, is_commercial = _EXACT_MAP[best_key]
        resolved_state = detected_state or state_hint
        logger.debug(f"Insurance substring match: '{raw_name}' → '{canonical}'")
        return NormalizedPayer(
            canonical_name=canonical,
            stedi_payer_id=stedi_id,
            search_query=search_q,
            state_hint=resolved_state,
            is_commercial=is_commercial,
            confidence=70,
        )

    # 4. BCBS keyword catch-all
    bcbs_keywords = ("blue cross", "bcbs", "bluecross", "blue shield", "anthem blue")
    if any(kw in normalized_key for kw in bcbs_keywords):
        # Try to extract state from name
        detected_state = state_hint
        logger.debug(f"Insurance BCBS fallback: '{raw_name}' → generic BCBS search")
        return NormalizedPayer(
            canonical_name="Blue Cross Blue Shield",
            stedi_payer_id=None,
            search_query="blue cross blue shield",
            state_hint=detected_state,
            is_commercial=True,
            confidence=60,
        )

    # 5. Unknown — return raw name as search query
    logger.warning(f"Insurance normalization: no match for '{raw_name}', using as-is")
    return NormalizedPayer(
        canonical_name=raw_name.title(),
        stedi_payer_id=None,
        search_query=raw_name,
        state_hint=state_hint,
        is_commercial=True,
        confidence=30,
    )
