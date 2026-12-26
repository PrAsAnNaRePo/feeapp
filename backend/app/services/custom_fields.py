from datetime import date
from typing import Any

from app.models import CustomFieldDef
from app.models.enums import CustomFieldType
from app.services.common import unprocessable


def _coerce(field: CustomFieldDef, value: Any) -> Any:
    match field.type:
        case CustomFieldType.TEXT:
            if not isinstance(value, str | int | float) or isinstance(value, bool):
                raise ValueError("must be text")
            text = str(value).strip()
            if len(text) > 500:
                raise ValueError("must be at most 500 characters")
            return text
        case CustomFieldType.NUMBER:
            if isinstance(value, bool):
                raise ValueError("must be a number")
            if isinstance(value, int | float):
                return value
            try:
                num = float(str(value).strip())
            except ValueError:
                raise ValueError("must be a number") from None
            return int(num) if num.is_integer() else num
        case CustomFieldType.DATE:
            try:
                return date.fromisoformat(str(value).strip()).isoformat()
            except ValueError:
                raise ValueError("must be a date (YYYY-MM-DD)") from None
        case CustomFieldType.SELECT:
            if value not in (field.options or []):
                raise ValueError(f"must be one of: {', '.join(field.options or [])}")
            return value


def clean_custom_fields(
    defs: list[CustomFieldDef], incoming: dict[str, Any], existing: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Merge incoming values over existing ones and validate against the org's definitions.

    - null / "" removes a value
    - keys of deleted definitions are dropped silently from existing data
    - unknown incoming keys are an error
    """
    by_key = {d.key: d for d in defs}
    unknown = sorted(set(incoming) - set(by_key))
    if unknown:
        raise unprocessable(f"unknown custom fields: {', '.join(unknown)}")

    merged = {k: v for k, v in (existing or {}).items() if k in by_key}
    merged.update(incoming)

    clean: dict[str, Any] = {}
    errors: list[str] = []
    for d in defs:
        value = merged.get(d.key)
        if value is None or (isinstance(value, str) and not value.strip()):
            if d.required:
                errors.append(f"{d.label} is required")
            continue
        try:
            clean[d.key] = _coerce(d, value)
        except ValueError as exc:
            errors.append(f"{d.label} {exc}")
    if errors:
        raise unprocessable("; ".join(errors))
    return clean
