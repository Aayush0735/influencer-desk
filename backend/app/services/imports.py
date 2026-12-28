"""CSV and Excel parsing, column mapping and row validation."""

import csv
import io
import re
import zipfile

from openpyxl import load_workbook

from app.config import get_settings
from app.utils.handles import parse_handle
from app.utils.taxonomy import find_niches

FIELDS = {
    "username": "Instagram username",
    "full_name": "Full name",
    "bio": "Bio",
    "niche": "Niche",
    "city": "City",
    "country": "Country",
    "followers": "Followers",
    "following": "Following",
    "posts_count": "Posts",
    "engagement_rate": "Engagement rate (%)",
    "languages": "Languages",
    "business_email": "Business email",
    "business_phone": "Business phone",
}
ALIASES = {
    "username": [
        "instagram username",
        "username",
        "handle",
        "instagram handle",
        "instagram",
        "ig handle",
        "ig",
        "profile",
        "profile url",
        "instagram url",
        "profile link",
        "account",
    ],
    "full_name": ["full name", "name", "creator name", "influencer name"],
    "bio": ["bio", "biography", "description"],
    "niche": ["niche", "category", "categories", "genre"],
    "city": ["city", "town"],
    "country": ["country", "location"],
    "followers": ["followers", "follower count", "followers count"],
    "following": ["following", "following count"],
    "posts_count": ["posts", "post count", "posts count", "media count"],
    "engagement_rate": ["engagement rate", "engagement", "er", "engagement %", "engagement rate (%)"],
    "languages": ["language", "languages"],
    "business_email": ["business email", "email", "e-mail", "email address"],
    "business_phone": ["business phone", "phone", "phone number", "mobile", "whatsapp"],
}
LISTS = {"niche", "languages"}
COUNTS = {"followers", "following", "posts_count"}


class ImportProblem(ValueError):
    """The file as a whole cannot be used. The message is shown to the user."""


def parse_file(filename: str, content: bytes) -> tuple[list[str], list[list[str]]]:
    s = get_settings()
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if suffix not in ("csv", "xlsx"):
        raise ImportProblem("Upload a .csv or .xlsx file. Save older .xls files as .xlsx first.")
    if len(content) > s.max_upload_mb * 1024 * 1024:
        raise ImportProblem(f"The file is larger than {s.max_upload_mb} MB.")
    if not content.strip():
        raise ImportProblem("The file is empty.")
    rows = _xlsx(content) if suffix == "xlsx" else _csv(content)
    rows = [r for r in rows if any(cell.strip() for cell in r)]
    if not rows:
        raise ImportProblem("The file has no rows.")
    header, body = rows[0], rows[1:]
    # A one-column list without a header: the first cell is itself a handle.
    if guess_mapping(header).get("username") is None and len(header) == 1 and (header[0].strip().startswith("@") or "instagram.com/" in header[0]):
        header, body = ["Instagram Username"], rows
    if not body:
        raise ImportProblem("The file has a header but no data rows.")
    if len(body) > s.max_upload_rows:
        raise ImportProblem(f"The file has {len(body):,} rows. The limit is {s.max_upload_rows:,}.")
    names, seen = [], {}
    for i, raw in enumerate(header):
        name = raw.strip() or f"Column {i + 1}"
        seen[name] = seen.get(name, 0) + 1
        names.append(name if seen[name] == 1 else f"{name} ({seen[name]})")
    return names, [(r + [""] * len(names))[: len(names)] for r in body]


def _csv(content: bytes) -> list[list[str]]:
    if b"\x00" in content[:4096] and not content.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise ImportProblem("This is not a text CSV file.")
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = content.decode("utf-16", errors="replace")
    else:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = content.decode("cp1252", errors="replace")
    first = text.lstrip().split("\n", 1)[0]
    delimiter = max(",;\t|", key=first.count) if any(d in first for d in ",;\t|") else ","
    try:
        return [list(row) for row in csv.reader(io.StringIO(text), delimiter=delimiter)]
    except csv.Error as exc:
        raise ImportProblem(f"The CSV file cannot be read: {exc}") from exc


def _xlsx(content: bytes) -> list[list[str]]:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if sum(i.file_size for i in archive.infolist()) > 200 * 1024 * 1024:
                raise ImportProblem("The workbook expands to more than 200 MB.")
        book = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except ImportProblem:
        raise
    except Exception as exc:
        raise ImportProblem("This is not a valid .xlsx workbook.") from exc
    rows = []
    for row in book.worksheets[0].iter_rows(values_only=True):
        rows.append([_cell(v) for v in row])
        if len(rows) > get_settings().max_upload_rows + 1:
            break
    book.close()
    return rows


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def guess_mapping(columns: list[str]) -> dict[str, str | None]:
    """Map our fields to the file's columns by their usual names."""
    clean = {re.sub(r"[_\-]+", " ", c.strip().lower()): c for c in reversed(columns)}
    return {ours: next((clean[a] for a in names if a in clean), None) for ours, names in ALIASES.items()}


def parse_count(text: str) -> int | None:
    """'25,000', '25k', '1.2M', '1.5 lakh' -> int. Anything else -> None."""
    match = re.fullmatch(r"\s*([\d,]*\.?\d+)\s*(k|m|lakh|lakhs|l)?\+?\s*", str(text).lower())
    if not match:
        return None
    scale = {"k": 1e3, "m": 1e6, "l": 1e5, "lakh": 1e5, "lakhs": 1e5}.get(match.group(2) or "", 1)
    return round(float(match.group(1).replace(",", "")) * scale)


def validate_rows(columns: list[str], rows: list[list[str]], mapping: dict[str, str | None]) -> dict:
    """Split rows into valid, invalid and duplicate. A bad optional value is dropped with a warning, never guessed."""
    if not mapping.get("username") or mapping["username"] not in columns:
        raise ImportProblem("Choose the column that holds the Instagram usernames.")
    index = {ours: columns.index(theirs) for ours, theirs in mapping.items() if ours in FIELDS and theirs in columns}
    valid, invalid, duplicates, first_row = [], [], [], {}
    for number, row in enumerate(rows, start=2):
        raw = row[index["username"]]
        handle, problem = parse_handle(raw)
        if problem:
            invalid.append({"row": number, "value": raw[:80], "reason": problem})
            continue
        if handle in first_row:
            duplicates.append({"row": number, "username": handle, "first_row": first_row[handle]})
            continue
        first_row[handle] = number
        data, warnings = _extras(row, index)
        valid.append({"row": number, "username": handle, "data": data, "warnings": warnings})
    return {"total": len(rows), "valid": valid, "invalid": invalid, "duplicates": duplicates}


def _extras(row: list[str], index: dict[str, int]) -> tuple[dict, list[str]]:
    data, warnings = {}, []
    for ours, position in index.items():
        value = row[position].strip()
        if ours == "username" or not value or value.lower() in ("na", "n/a", "-", "none", "null", "unknown"):
            continue
        if ours in COUNTS:
            count = parse_count(value)
            if count is None:
                warnings.append(f"{FIELDS[ours]} '{value[:30]}' is not a number")
            else:
                data[ours] = count
        elif ours == "engagement_rate":
            try:
                rate = float(value.rstrip("% "))
                if not 0 <= rate <= 100:
                    raise ValueError
                data[ours] = rate
            except ValueError:
                warnings.append(f"Engagement rate '{value[:30]}' is not a percentage")
        elif ours in LISTS:
            parts = [p.strip() for p in re.split(r"[,;/|]", value) if p.strip()]
            data[ours] = list(dict.fromkeys((find_niches(p) or [p.title()])[0] for p in parts)) if ours == "niche" else parts
        else:
            data[ours] = value[:2000]
    return data, warnings
