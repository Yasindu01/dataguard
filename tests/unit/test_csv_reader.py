import pytest

from dataguard.services.csv_reader import InvalidCsvError, read_csv


def write(tmp_path, content: bytes):
    path = tmp_path / "file.csv"
    path.write_bytes(content)
    return path


def test_values_are_read_as_text(tmp_path):
    table = read_csv(write(tmp_path, b"id,price,note\n007,5.40,NA\n"))

    assert table.iloc[0].to_dict() == {"id": "007", "price": "5.40", "note": "NA"}


def test_byte_order_mark_is_not_part_of_the_first_column(tmp_path):
    table = read_csv(write(tmp_path, b"\xef\xbb\xbfid,x\n1,2\n"))

    assert list(table.columns) == ["id", "x"]


def test_short_row_gets_empty_cells_and_blank_line_is_kept(tmp_path):
    table = read_csv(write(tmp_path, b"id,x\n1\n\n3,4\n"))

    assert table.to_dict("records") == [
        {"id": "1", "x": ""},
        {"id": "", "x": ""},
        {"id": "3", "x": "4"},
    ]


def test_comma_and_line_break_inside_quotes_belong_to_the_value(tmp_path):
    table = read_csv(write(tmp_path, b'id,x\n1,"a,b\nc"\n2,d\n'))

    assert list(table["x"]) == ["a,b\nc", "d"]


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"", "first line"),
        (b"id,\n1,2\n", "first line"),
        (b"id,id\n1,2\n", "same name"),
        (b"id,x\n1,2\n1,2,3\n", "row 2 has more cells"),
        (b"id\n\xff\xfe\n", "UTF-8"),
        (b"\x89PNG\r\n\x1a\n\x00\x00", "UTF-8"),
        (b'id\n"never closed\n', "not a valid"),
    ],
)
def test_unreadable_file_is_refused(tmp_path, content, message):
    with pytest.raises(InvalidCsvError, match=message):
        read_csv(write(tmp_path, content))
