"""Extract editorial dates without treating capture timestamps as publication dates."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any


_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_DATETIME = re.compile(
    r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}"
    r"(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})?$"
)
_DAY_FIRST = re.compile(
    r"^(?P<day>\d{1,2})/(?P<month>\d{1,2})/(?P<year>\d{4})"
    r"(?:\s*(?:-\s*|\s+)(?P<time>\d{2}:\d{2}"
    r"(?::\d{2}(?:\.\d{1,6})?)?)(?P<zone>Z|[+-]\d{2}:\d{2})?)?$"
)
_TIME_ONLY = re.compile(r"^\d{1,2}:\d{2}$")
_DATE_TOKEN = re.compile(
    r"\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}"
    r"(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})?)?"
    r"|\d{1,2}/\d{1,2}/\d{4}(?:\s*(?:-\s*|\s+)\d{2}:\d{2}"
    r"(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})?)?"
    r"|\d{1,2}:\d{2}"
)
_FRONT_MATTER_FIELD = re.compile(
    r"^(?P<key>[A-Za-z_][A-Za-z0-9_-]*):\s*(?P<value>.*)$"
)
_G24_BYLINE = re.compile(
    r"\bG24\.gal\s+(?P<date>\d{1,2}/\d{1,2}/\d{4}\s+\d{2}:\d{2})",
    re.IGNORECASE,
)


def _front_matter(text: str) -> tuple[dict[str, str], str]:
    lines = text.lstrip("\ufeff").splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text

    fields: dict[str, str] = {}
    for index, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return fields, "\n".join(lines[index + 1 :])
        match = _FRONT_MATTER_FIELD.match(line)
        if match:
            fields[match.group("key").lower()] = match.group("value").strip()
    return {}, text


def _scalar_value(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def _parsed_date(original: str, provenance: str) -> dict[str, Any]:
    value = _scalar_value(original)
    parsed: dict[str, Any] = {
        "original": original,
        "normalized": None,
        "precision": "unknown",
        "timezone": None,
        "provenance": provenance,
    }
    if not value:
        return parsed

    if _ISO_DATE.fullmatch(value):
        try:
            parsed_date = date.fromisoformat(value)
        except ValueError:
            return parsed
        parsed.update(normalized=parsed_date.isoformat(), precision="day")
        return parsed

    if _ISO_DATETIME.fullmatch(value):
        try:
            parsed_datetime = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return parsed
        has_seconds = bool(re.search(r"[ T]\d{2}:\d{2}:\d{2}", value))
        timespec = "microseconds" if "." in value else (
            "seconds" if has_seconds else "minutes"
        )
        parsed.update(
            normalized=parsed_datetime.isoformat(timespec=timespec),
            precision="second" if has_seconds else "minute",
            timezone=(
                parsed_datetime.strftime("%z")[:3]
                + ":"
                + parsed_datetime.strftime("%z")[3:]
                if parsed_datetime.utcoffset() is not None
                else None
            ),
        )
        return parsed

    day_first = _DAY_FIRST.fullmatch(value)
    if day_first:
        try:
            parsed_date = date(
                int(day_first.group("year")),
                int(day_first.group("month")),
                int(day_first.group("day")),
            )
        except ValueError:
            return parsed
        time_value = day_first.group("time")
        if not time_value:
            parsed.update(normalized=parsed_date.isoformat(), precision="day")
            return parsed
        zone = day_first.group("zone") or ""
        iso_value = f"{parsed_date.isoformat()}T{time_value}{zone}"
        try:
            parsed_datetime = datetime.fromisoformat(iso_value.replace("Z", "+00:00"))
        except ValueError:
            return parsed
        has_seconds = time_value.count(":") == 2
        timespec = "microseconds" if "." in time_value else (
            "seconds" if has_seconds else "minutes"
        )
        offset = parsed_datetime.strftime("%z")
        parsed.update(
            normalized=parsed_datetime.isoformat(timespec=timespec),
            precision="second" if has_seconds else "minute",
            timezone=f"{offset[:3]}:{offset[3:]}" if offset else None,
        )
        return parsed

    if _TIME_ONLY.fullmatch(value):
        parsed["precision"] = "time"
    return parsed


def _body_updated(text: str) -> dict[str, Any] | None:
    lines = text.splitlines()
    for line_index, line in enumerate(lines):
        match = re.search(r"Última actualización", line, re.IGNORECASE)
        if match:
            label = "ultima_actualizacion"
            tail = line[match.end() :]
        elif re.match(r"^\s*Actualizad[oa]\s+a\b", line, re.IGNORECASE):
            match = re.search(r"Actualizad[oa]", line, re.IGNORECASE)
            assert match is not None
            label = "actualizado"
            tail = line[match.end() :]
        else:
            continue

        candidates = [tail]
        if not tail.strip() and line.strip().lower() in {
            "última actualización",
            "ultima actualización",
            "ultima actualizacion",
        }:
            if line_index + 1 < len(lines):
                candidates.append(lines[line_index + 1])

        for candidate in candidates:
            candidate = re.sub(r"^\s*(?::|-)?\s*", "", candidate)
            candidate = re.sub(r"^(?:a\s+las|a)\s+", "", candidate, flags=re.IGNORECASE)
            token = _DATE_TOKEN.match(candidate)
            if token:
                return _parsed_date(token.group(0).strip(), f"body:{label}")
    return None


def extract_editorial_dates(text: str) -> dict[str, Any]:
    fields, body = _front_matter(text)

    published_raw = fields.get("published", "")
    published: dict[str, Any] | None = None
    if published_raw:
        published = _parsed_date(published_raw, "front_matter:published")
    else:
        byline = _G24_BYLINE.search(body)
        if byline:
            published = _parsed_date(byline.group("date"), "body:g24_byline")

    update_candidates = [
        _parsed_date(fields[key], f"front_matter:{key}")
        for key in ("updated", "modified")
        if fields.get(key)
    ]
    body_update = _body_updated(body)
    if body_update:
        update_candidates.append(body_update)

    updated = next(
        (candidate for candidate in update_candidates if candidate["normalized"]),
        update_candidates[0] if update_candidates else None,
    )
    editorial = next(
        (
            candidate
            for candidate in (updated, published)
            if candidate and candidate["normalized"]
        ),
        None,
    )
    editorial_value = (
        {**editorial, "basis": "updated" if editorial is updated else "published"}
        if editorial
        else None
    )
    return {
        "published": published,
        "updated": updated,
        "editorial": editorial_value,
    }
