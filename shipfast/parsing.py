from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

TASHKENT_TZ = timezone(timedelta(hours=5))

_EMPTY_TOKENS = {"", "-", "n/a", "na", "null", "none"}
_CURRENCY_RE = re.compile(r"(?:so'm|som|uzs|usd|kzt|\$)", re.IGNORECASE)
_SPACE_RE = re.compile(r"[\s\u00a0\u202f\u2009]+")
_WEIGHT_RE = re.compile(r"^\s*([+-]?\d+(?:[.,]\d+)?)\s*(kg|g)?\s*$", re.IGNORECASE)
_EPOCH_RE = re.compile(r"^\d{9,11}$")
_TZ_SUFFIX_RE = re.compile(r"(Z|[+-]\d{2}:?\d{2})$", re.IGNORECASE)


def _is_empty(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and value.strip().lower() in _EMPTY_TOKENS:
        return True
    return False


def parse_amount(value: object) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"Invalid amount: {value!r}")
    if isinstance(value, int):
        return Decimal(value).quantize(Decimal("0.01"))
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError(f"Non-finite Decimal: {value!r}")
        exp = value.as_tuple().exponent
        if isinstance(exp, int) and exp < -2:
            raise ValueError(f"More than 2 decimal places: {value!r}")
        return value.quantize(Decimal("0.01"))
    if not isinstance(value, str):
        raise ValueError(f"Unsupported amount type: {type(value).__name__}")

    if value.strip().lower() in _EMPTY_TOKENS:
        return None

    s = _CURRENCY_RE.sub("", value)
    s = _SPACE_RE.sub("", s)
    if not s or s == "-":
        raise ValueError(f"Invalid amount: {value!r}")

    negative = False
    if s.startswith("-"):
        negative = True
        s = s[1:]
    if not s or not s[0].isdigit():
        raise ValueError(f"Invalid amount: {value!r}")

    has_dot = "." in s
    has_comma = "," in s

    if has_dot and has_comma:
        last_dot = s.rfind(".")
        last_comma = s.rfind(",")
        dec_sep, thou_sep = (".", ",") if last_dot > last_comma else (",", ".")
        if s.count(dec_sep) != 1:
            raise ValueError(f"Invalid amount separators: {value!r}")
        int_part, dec_part = s.split(dec_sep)
        if not (1 <= len(dec_part) <= 2 and dec_part.isdigit()):
            raise ValueError(f"Invalid decimal part: {value!r}")
        _validate_thousands(int_part, thou_sep, value)
        normalized = f"{int_part.replace(thou_sep, '')}.{dec_part}"
    elif has_dot or has_comma:
        sep = "." if has_dot else ","
        parts = s.split(sep)
        if len(parts) == 2 and 1 <= len(parts[1]) <= 2 and parts[0].isdigit() and parts[1].isdigit():
            normalized = f"{parts[0]}.{parts[1]}"
        else:
            _validate_thousands(s, sep, value)
            normalized = s.replace(sep, "")
    else:
        if not s.isdigit():
            raise ValueError(f"Invalid amount: {value!r}")
        normalized = s

    if negative:
        normalized = f"-{normalized}"

    try:
        return Decimal(normalized).quantize(Decimal("0.01"))
    except InvalidOperation as exc:
        raise ValueError(f"Invalid amount: {value!r}") from exc


def _validate_thousands(int_part: str, sep: str, original: object) -> None:
    groups = int_part.split(sep)
    if not (1 <= len(groups[0]) <= 3 and groups[0].isdigit()):
        raise ValueError(f"Invalid thousands grouping: {original!r}")
    for g in groups[1:]:
        if len(g) != 3 or not g.isdigit():
            raise ValueError(f"Invalid thousands grouping: {original!r}")


def parse_datetime(value: object) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"Invalid datetime: {value!r}")

    s = value.strip()
    if not s:
        return None

    if _EPOCH_RE.match(s):
        dt = datetime.fromtimestamp(int(s), tz=timezone.utc)
        return dt.astimezone(TASHKENT_TZ).replace(tzinfo=None)

    if _TZ_SUFFIX_RE.search(s):
        iso = s[:-1] + "+00:00" if s[-1] in ("Z", "z") else s
        try:
            dt = datetime.fromisoformat(iso)
        except ValueError as exc:
            raise ValueError(f"Invalid ISO datetime: {value!r}") from exc
        if dt.tzinfo is None:
            raise ValueError(f"Missing timezone: {value!r}")
        return dt.astimezone(TASHKENT_TZ).replace(tzinfo=None)

    formats = (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M",
        "%d.%m.%Y %H:%M:%S",
        "%d.%m.%Y %H:%M",
        "%m/%d/%Y %H:%M:%S",
        "%m/%d/%Y %H:%M",
    )
    for fmt in formats:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue

    raise ValueError(f"Invalid datetime: {value!r}")


def parse_date(value: object) -> date | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"Invalid date: {value!r}")

    s = value.strip()
    if not s:
        return None

    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue

    raise ValueError(f"Invalid date: {value!r}")


def parse_weight(value: object) -> float | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"Invalid weight: {value!r}")

    s = value.strip()
    if not s:
        return None

    m = _WEIGHT_RE.match(s)
    if not m:
        raise ValueError(f"Invalid weight: {value!r}")

    num = float(m.group(1).replace(",", "."))
    unit = (m.group(2) or "kg").lower()
    kg = num / 1000.0 if unit == "g" else num
    return round(kg, 3)


def normalize_phone(value: object) -> str | None:
    if value is None:
        return None
    digits = re.sub(r"\D", "", str(value))
    if len(digits) == 12 and digits.startswith("998"):
        return f"+{digits}"
    if len(digits) == 9:
        return f"+998{digits}"
    if len(digits) == 10 and digits.startswith("8"):
        return f"+998{digits[1:]}"
    return None