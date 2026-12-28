"""Agent 8: checks the format of contact details.

A correct format does not show that a number or mailbox works. Only a person can mark a contact as verified.
"""

import re

import phonenumbers
from email_validator import EmailNotValidError, validate_email

from app.schemas.agents import ContactCheck

DISPOSABLE = {"mailinator.com", "guerrillamail.com", "10minutemail.com", "tempmail.com", "yopmail.com", "trashmail.com"}


class ContactVerificationAgent:
    name = "Contact Verification Agent"

    def phone(self, raw: str, region: str | None = None) -> ContactCheck:
        digits = re.sub(r"\D", "", raw)
        try:
            number = phonenumbers.parse(raw, region)
        except phonenumbers.NumberParseException as exc:
            no_country = exc.error_type == phonenumbers.NumberParseException.INVALID_COUNTRY_CODE and len(digits) >= 8
            return ContactCheck(
                contact_type="phone",
                value=raw.strip(),
                validation_status="incomplete" if no_country or len(digits) < 8 else "invalid",
                flags=["Country code missing" if no_country else "Too few digits" if len(digits) < 8 else "Not a phone number"],
            )
        flags = [] if raw.strip().startswith("+") else ["Country code assumed from the campaign location"]
        if len(set(digits[-7:])) == 1:
            flags.append("Repeated digits; likely a placeholder")
        reason = phonenumbers.is_possible_number_with_reason(number)
        if reason == phonenumbers.ValidationResult.TOO_SHORT:
            return ContactCheck(contact_type="phone", value=raw.strip(), validation_status="incomplete", flags=["Too few digits"])
        value = phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)
        if not phonenumbers.is_valid_number(number):
            return ContactCheck(contact_type="phone", value=value, validation_status="invalid", flags=["Not a valid number for its country"])
        return ContactCheck(contact_type="phone", value=value, validation_status="valid_format", flags=flags)

    def email(self, raw: str) -> ContactCheck:
        text = raw.strip()
        if "@" in text and "." not in text.rsplit("@", 1)[1]:
            return ContactCheck(contact_type="email", value=text, validation_status="incomplete", flags=["Domain is incomplete"])
        try:
            parsed = validate_email(text, check_deliverability=False, test_environment=True)
        except EmailNotValidError as exc:
            return ContactCheck(contact_type="email", value=text, validation_status="invalid", flags=[str(exc)[:150]])
        flags = ["Disposable email domain"] if parsed.domain.lower() in DISPOSABLE else []
        return ContactCheck(contact_type="email", value=parsed.normalized.lower(), validation_status="valid_format", flags=flags)
