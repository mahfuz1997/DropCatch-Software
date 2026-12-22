import csv
import io
import json
import zipfile

import pytest

from dropcatch import selling


@pytest.fixture
def owned(db):
    for d, ask, floor, st in (("a.com", 1250.5, 900, "owned"), ("b.io", None, None, "owned"), ("c.com", 5_000_000, None, "owned"),
                              ("sold.com", 100, None, "sold")):
        db.x("INSERT INTO portfolio(domain, asking, floor, status) VALUES (?,?,?,?)", (d, ask, floor, st))
    return db


def table(res):
    return list(csv.reader(io.StringIO(res["csv"])))


def test_a_marketplaces_own_columns_are_filled_in_and_the_rest_left_blank(owned):
    head = "Domain,Buy Now,Floor Price,Min Offer,Lease to Own,Show Buy Now,Max Lease Period\nexample.com,100,50,50,N,Y,12\n"
    res = selling.fill(owned, head.encode())
    assert table(res) == [["Domain", "Buy Now", "Floor Price", "Min Offer", "Lease to Own", "Show Buy Now", "Max Lease Period"],
                          ["a.com", "1250.50", "900", "900", "", "", ""], ["c.com", "5000000", "", "", "", "", ""]]
    assert res["blank"] == ["Lease to Own", "Show Buy Now", "Max Lease Period"]
    res = selling.fill(owned, "Domain Name;For Sale;Price;Minimum Price;Currency\n".encode())
    assert res["csv"].splitlines()[1] == "a.com;Yes;1250.50;900;USD"


def xlsx(rows, notes):
    b, strings = io.BytesIO(), []
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'

    def sheet(rs):
        out = ""
        for i, r in enumerate(rs, 1):
            cells = ""
            for j, v in enumerate(r):
                if v:
                    strings.append(v)
                    cells += f'<c r="{chr(65 + j)}{i}" t="s"><v>{len(strings) - 1}</v></c>'
            out += f'<row r="{i}">{cells}</row>'
        return f"<worksheet {ns}><sheetData>{out}</sheetData></worksheet>"
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", sheet(notes))
        z.writestr("xl/worksheets/sheet2.xml", sheet(rows))
        z.writestr("xl/sharedStrings.xml", f"<sst {ns}>" + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>")
    return b.getvalue()


def test_an_excel_template_with_a_sheet_of_explanations_works(owned):
    res = selling.fill(owned, xlsx([["Read me first"], ["Domain", "", "Buy Now Price"]], [["Domain", "The name to list"]]))
    assert table(res)[0] == ["Domain", "", "Buy Now Price"] and table(res)[1] == ["a.com", "", "1250.50"]


def test_files_that_are_no_template_are_refused_with_a_reason(owned, db):
    for raw in (b"hello", b"PK\x03\x04broken", b"Domain,Notes\n"):
        with pytest.raises(ValueError):
            selling.fill(owned, raw)
    db.x("DELETE FROM portfolio")
    with pytest.raises(ValueError, match="asking price"):
        selling.fill(db, b"Domain,Price\n")


def test_the_for_sale_site_has_a_page_for_every_owned_name_and_no_list_of_them(owned):
    data, n = selling.site(owned, "me@example.com")
    z = zipfile.ZipFile(io.BytesIO(data))
    assert n == 3 and "one-by-one/sold.com/index.html" not in z.namelist()
    one = z.read("one-by-one/a.com/index.html").decode()
    assert "$1,250.50" in one and "mailto:me@example.com?subject=Offer%20for%20a.com" in one
    assert "Make an offer" in z.read("one-by-one/b.io/index.html").decode()
    every = z.read("all-names/index.html").decode()
    assert "a.com" not in every and json.loads(z.read("all-names/names/a.com.json")) == {"price": "$1,250.50"}


def test_the_email_address_cannot_carry_code_into_the_page(owned):
    for bad in ("", "me", '"><script>@x.com', "a b@x.com"):
        with pytest.raises(ValueError):
            selling.site(owned, bad)
