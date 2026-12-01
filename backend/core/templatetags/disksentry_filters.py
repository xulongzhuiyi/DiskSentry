from __future__ import annotations

import datetime as dt

from django import template

register = template.Library()


@register.filter
def human_bytes(value) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "-"
    sign = "-" if number < 0 else ""
    number = abs(number)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):
        if number < 1024 or unit == "PiB":
            if unit == "B":
                return f"{sign}{int(number)} B"
            return f"{sign}{number:.1f} {unit}"
        number /= 1024
    return f"{sign}{number:.1f} PiB"


@register.filter
def severity_class(value) -> str:
    return {"critical": "critical", "warning": "warning", "info": "info"}.get(str(value), "info")


@register.filter
def dict_get(value, key):
    if isinstance(value, dict):
        return value.get(key)
    return getattr(value, key, None)


@register.filter
def epoch_date(value) -> str:
    try:
        return dt.datetime.fromtimestamp(float(value)).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError, OSError, OverflowError):
        return "-"
