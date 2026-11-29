from records import parse_record


def test_quoted_comma():
    assert parse_record('sku,"blue, large",4') == ["sku", "blue, large", "4"]


def test_escaped_quote():
    assert parse_record('sku,"12"" screen",4') == ["sku", '12" screen', "4"]


def test_empty_last_column():
    assert parse_record("sku,blue,") == ["sku", "blue", ""]


def test_unquoted_record():
    assert parse_record("sku,blue,4") == ["sku", "blue", "4"]
