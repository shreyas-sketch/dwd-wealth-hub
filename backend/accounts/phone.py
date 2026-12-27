"""Mobile number normalisation. Everything is stored as E.164 (+91XXXXXXXXXX, +447XXXXXXXXX, …).

India is the default country, so a bare 10-digit number is Indian. Any other country needs its country picked on the
form, or the number typed with + (or 00) and the country code. The country is never guessed from the digits.
"""
from __future__ import annotations

import re

import phonenumbers
from phonenumbers import NumberParseException, PhoneNumberFormat, PhoneNumberType

_DIGITS = re.compile(r"\D+")
# In the US, Canada and a few others a mobile can't be told apart from a landline.
_MOBILE = {PhoneNumberType.MOBILE, PhoneNumberType.FIXED_LINE_OR_MOBILE}


class InvalidPhone(ValueError):
    pass


def normalise_in_mobile(raw: str) -> str:
    """Accepts 9876543210, 09876543210, 919876543210, +91 98765-43210.
    Rejects anything that is not a 10-digit Indian mobile starting 6–9."""
    digits = _DIGITS.sub("", raw or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) != 10 or digits[0] not in "6789":
        raise InvalidPhone("Enter a 10-digit Indian mobile number.")
    if len(set(digits)) == 1:
        raise InvalidPhone("Enter a valid mobile number.")
    return "+91" + digits


def normalise_mobile(raw: str, country: str = "IN") -> str:
    """E.164 for a mobile number in `country` (ISO code, e.g. "GB"). A number typed with + or 00 says its own country,
    which wins over `country`."""
    s = (raw or "").strip()
    if s.startswith("00"):
        s = "+" + s[2:]
    intl = s.startswith("+")
    country = (country or "IN").strip().upper()
    if intl and _DIGITS.sub("", s).startswith("91") or not intl and country == "IN":
        return normalise_in_mobile(s)
    try:
        n = phonenumbers.parse(s, None if intl else country)
    except NumberParseException:
        raise InvalidPhone("Enter a valid mobile number for the country you picked.")
    if not phonenumbers.is_valid_number(n) or phonenumbers.number_type(n) not in _MOBILE:
        raise InvalidPhone("Enter a valid mobile number for the country you picked.")
    return phonenumbers.format_number(n, PhoneNumberFormat.E164)


def mask(e164: str) -> str:
    """+919876543210 → +91 98•••••210; +447400123456 → +44 74•••••456"""
    try:
        n = phonenumbers.parse(e164, None)
        cc, d = str(n.country_code), phonenumbers.national_significant_number(n)
    except NumberParseException:
        cc, d = e164[1:3], e164[3:]
    return f"+{cc} {d[:2]}•••••{d[-3:]}"
