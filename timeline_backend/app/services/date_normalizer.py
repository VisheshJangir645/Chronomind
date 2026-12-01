import re
from datetime import datetime
from typing import Optional, Tuple
from dateutil import parser as du_parser


BCE_RE = re.compile(r'\b(\d{1,4})\s*(?:BCE|BC)\b', re.IGNORECASE)
CE_EXPLICIT_RE = re.compile(r'\b(\d{1,4})\s*(?:CE|AD)\b', re.IGNORECASE)
YEAR_4DIGIT_RE = re.compile(r'\b(1[0-9]{3}|20[0-2][0-9]|2030)\b')
YEAR_3DIGIT_CTX_RE = re.compile(
    r'\b(?:in|on|by|from|around|circa|until|before|after)\s+(\d{3})\b',
    re.IGNORECASE,
)
ISO_DATE_RE = re.compile(r'^(-?\d{1,4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?$')
CENTURY_RE = re.compile(r'(early|mid|late)?\-?\s*(\d{1,2})(?:st|nd|rd|th)?\s*century', re.IGNORECASE)

MONTHS = {
    'January': '01', 'February': '02', 'March': '03', 'April': '04',
    'May': '05', 'June': '06', 'July': '07', 'August': '08',
    'September': '09', 'October': '10', 'November': '11', 'December': '12',
}

EPOCH_START_YEARS = {
    "mughal": ("1526-04-20", 1526),
    "roman empire": ("0027-01-01", 27),
    "french revolution": ("1789-05-05", 1789),
    "victorian": ("1837-06-20", 1837),
    "cold war": ("1947-03-12", 1947),
    "world war i": ("1914-07-28", 1914),
    "world war ii": ("1939-09-01", 1939),
    "renaissance": ("1300-01-01", 1300),
}


def extract_year_info(text: str) -> Optional[Tuple[str, int, bool]]:
    """Extract (zero-padded year string, signed integer year, is_bce) from text."""
    bce_match = BCE_RE.search(text)
    if bce_match:
        year_val = int(bce_match.group(1))
        if 1 <= year_val <= 4000:
            return str(year_val).zfill(4), -year_val, True

    ce_explicit = CE_EXPLICIT_RE.search(text)
    if ce_explicit:
        year_val = int(ce_explicit.group(1))
        if 1 <= year_val <= 2030:
            return str(year_val).zfill(4), year_val, False

    y4_match = YEAR_4DIGIT_RE.search(text)
    if y4_match:
        year_val = int(y4_match.group(1))
        return str(year_val).zfill(4), year_val, False

    y3_match = YEAR_3DIGIT_CTX_RE.search(text)
    if y3_match:
        year_val = int(y3_match.group(1))
        if 100 <= year_val <= 999:
            return str(year_val).zfill(4), year_val, False

    return None


def extract_full_date(text: str, year_str: str, is_bce: bool = False) -> str:
    """Resolve Month DD, YYYY or DD Month YYYY within text, defaulting to YYYY-01-01."""
    raw_year = str(int(year_str))
    prefix = f"-{year_str}" if is_bce else year_str
    for mname, mnum in MONTHS.items():
        m1 = re.search(rf'{mname}\s+(\d{{1,2}}),?\s+{raw_year}', text, re.IGNORECASE)
        if m1:
            return f"{prefix}-{mnum}-{m1.group(1).zfill(2)}"
        m2 = re.search(rf'(\d{{1,2}})\s+{mname}\s+{raw_year}', text, re.IGNORECASE)
        if m2:
            return f"{prefix}-{mnum}-{m2.group(1).zfill(2)}"
    return f"{prefix}-01-01"


def normalize_date_string(raw_value: str) -> Tuple[str, Optional[int]]:
    """
    Normalize heterogeneous date strings (ISO, Month DD YYYY, BCE/CE, centuries, epochs)
    into (ISO-like sortable date string, integer year or None).
    """
    if not raw_value or not str(raw_value).strip():
        return "Unknown", None

    text = str(raw_value).strip()

    # 1. Exact or partial ISO string (e.g. -0044-03-15, 1776-07-04, 1945)
    iso_match = ISO_DATE_RE.match(text)
    if iso_match:
        year_val = int(iso_match.group(1))
        is_bce = year_val < 0
        abs_year = str(abs(year_val)).zfill(4)
        month = (iso_match.group(2) or "01").zfill(2)
        day = (iso_match.group(3) or "01").zfill(2)
        prefix = f"-{abs_year}" if is_bce else abs_year
        return f"{prefix}-{month}-{day}", year_val

    # 2. Explicit BCE / BC or historical year
    year_info = extract_year_info(text)
    if year_info and BCE_RE.search(text):
        year_str, year_int, is_bce = year_info
        return extract_full_date(text, year_str, is_bce), year_int

    # 3. Century expression (e.g. "early 19th century")
    century_match = CENTURY_RE.search(text)
    if century_match:
        modifier = (century_match.group(1) or "").lower()
        century = int(century_match.group(2))
        base_year = (century - 1) * 100
        start_year = base_year
        if modifier == "mid":
            start_year = base_year + 34
        elif modifier == "late":
            start_year = base_year + 67
        return f"{start_year:04d}-01-01", start_year

    # 4. Epoch keyword lookup
    lower = text.lower()
    for keyword, (iso_start, year_int) in EPOCH_START_YEARS.items():
        if keyword in lower:
            return iso_start, year_int

    # 5. python-dateutil for natural dates (e.g., "July 4, 1776", "18 Jun 1815")
    try:
        parsed = du_parser.parse(text, fuzzy=True, default=datetime(1, 1, 1))
        return f"{parsed.year:04d}-{parsed.month:02d}-{parsed.day:02d}", parsed.year
    except Exception:
        pass

    # 6. Fallback to embedded historical year
    if year_info:
        year_str, year_int, is_bce = year_info
        return extract_full_date(text, year_str, is_bce), year_int

    return "Unknown", None


def date_sort_key(date_str: str) -> Tuple[int, int, int]:
    """Return numeric (year, month, day) tuple supporting negative BCE years."""
    if not date_str:
        return (999999, 12, 31)
    m = ISO_DATE_RE.match(str(date_str).strip())
    if not m:
        return (999999, 12, 31)
    return (int(m.group(1)), int(m.group(2) or 1), int(m.group(3) or 1))
