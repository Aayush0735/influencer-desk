import io

import pytest
from openpyxl import Workbook

from app.services.imports import ImportProblem, guess_mapping, parse_count, parse_file, validate_rows
from app.utils.handles import parse_handle


@pytest.mark.parametrize(
    "raw,handle",
    [
        ("@Fashion_Creator_01", "fashion_creator_01"),
        ("  travel.creator ", "travel.creator"),
        ("https://www.instagram.com/Some.One/?hl=en", "some.one"),
        ("instagram.com/abc", "abc"),
        ("a" * 30, "a" * 30),
    ],
)
def test_valid_handles(raw, handle):
    assert parse_handle(raw) == (handle, None)


@pytest.mark.parametrize(
    "raw", ["", None, "@", "has space", "bad!!", ".start", "end.", "two..dots", "a" * 31, "https://evil.com/abc", "https://www.instagram.com/p/ABC/", "ünïcode", "a\nb"]
)
def test_invalid_handles_are_explained(raw):
    handle, reason = parse_handle(raw)
    assert handle is None and reason


def test_csv_with_bom_semicolons_and_duplicates():
    columns, rows = parse_file("x.csv", "\ufeffIG Handle;Followers\n@one;25k\nONE;1\nhttps://instagram.com/one;2\n@two;oops\n;3\n".encode())
    mapping = guess_mapping(columns)
    assert mapping["username"] == "IG Handle" and mapping["followers"] == "Followers"
    result = validate_rows(columns, rows, mapping)
    assert [r["username"] for r in result["valid"]] == ["one", "two"]
    assert result["valid"][0]["data"] == {"followers": 25000}
    assert result["valid"][1]["data"] == {} and result["valid"][1]["warnings"]  # never guessed
    assert [d["first_row"] for d in result["duplicates"]] == [2, 2]
    assert len(result["invalid"]) == 1


def test_headerless_single_column():
    assert parse_file("x.csv", b"@one\n@two\n") == (["Instagram Username"], [["@one"], ["@two"]])


def test_excel():
    book = Workbook()
    for row in (["Username", "Followers"], ["@one", 1200], ["@two", None]):
        book.active.append(row)
    data = io.BytesIO()
    book.save(data)
    assert parse_file("x.xlsx", data.getvalue()) == (["Username", "Followers"], [["@one", "1200"], ["@two", ""]])


@pytest.mark.parametrize("name,content", [("x.pdf", b"a"), ("x.csv", b""), ("x.csv", b"username\n"), ("x.xlsx", b"not a zip"), ("x.csv", b"\x00\x01\x02")])
def test_unusable_files(name, content):
    with pytest.raises(ImportProblem):
        parse_file(name, content)


@pytest.mark.parametrize("text,value", [("25,000", 25000), ("1.2M", 1_200_000), ("1.5 lakh", 150_000), ("20k+", 20000), ("many", None), ("-5", None)])
def test_counts(text, value):
    assert parse_count(text) == value


def test_upload_api_reports_every_row(manager):
    up = manager.upload("sample_influencers_messy.xlsx")
    result = manager.post(f"/uploads/{up['id']}/validate", {"mapping": up["mapping"]})
    assert (result["total"], result["valid_count"], result["invalid_count"], result["duplicate_count"]) == (20, 13, 5, 2)
    assert result["warnings"][0]["username"] == "nobody.knows_sim"


def test_viewer_cannot_upload(viewer):
    viewer.call("POST", "/uploads", 403, files={"file": ("a.csv", b"username\na")})
