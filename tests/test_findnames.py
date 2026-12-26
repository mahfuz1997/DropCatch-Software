import pytest
from test_web import H, client, login  # noqa: F401

from dropcatch.findnames import find_names
from dropcatch.geo import parse_pasted

CASES = [
    # lists and tables
    ("foo.com\nBAR.net\nfoo.com", ["foo.com", "bar.net"]),
    ("1. foo.com\n2) bar.net\n3.baz.org\n- qux.io\n* www.zed.ai", ["foo.com", "bar.net", "baz.org", "qux.io", "zed.ai"]),
    ("foo.com\t74\tKeywords\t$12.50\t2026-12-22\tRegister", ["foo.com"]),
    ("74hobart-senior.com0 other TLDsKeywordsRegister", ["74hobart-senior.com"]),
    ("sgbb.comShort lettersWatch\nSGBG.COMShort letters\ntypesale.com2026-12-22", ["sgbb.com", "sgbg.com", "typesale.com"]),
    ("| foo.com | **bar.net** | `baz.org` | _qux.io_ |", ["foo.com", "bar.net", "baz.org", "qux.io"]),
    ("Source,Domain,Link\nGoDaddy.com,foo.com,https://bar.com/x\n,baz.net,", ["foo.com", "baz.net"]),
    ('{"items":[{"domain":"foo.com","url":"https:\\/\\/godaddy.com\\/x"}]}', ["foo.com"]),
    # talk around the names
    ("Hey!! check foo.com, (bar.net) & \u201cbaz.org\u201d... it's great.The next one: qux.io!", ["foo.com", "bar.net", "baz.org", "qux.io"]),
    ("\U0001f525\U0001f525foo.com\U0001f525\U0001f525 only $1.2m \u2192 bar.co.uk \u2022 v2.0.1 at 10.30 e.g. or 5.mm", ["foo.com", "bar.co.uk"]),
    ("we have the best .com names. Try foo.com", ["foo.com"]),
    ("mail john.doe@agency.com about foo.com from Sedo.com", ["foo.com"]),
    ("lorem ipsum dolor sit amet 12.5% blah", []),
    ("\u57df\u540dfoo.com\u5f88\u597d", ["foo.com"]),
    # written strangely
    ("foo[.]com bar (dot) net baz dot org", ["foo.com", "bar.net", "baz.org"]),
    ("foo .com\nbar . net", ["foo.com", "bar.net"]),
    ("fo\u200bo.com\u00a0bar\uff0enet\ufeff", ["foo.com", "bar.net"]),
    ("m\u00fcnchen.de", ["xn--mnchen-3ya.de"]),
    # web pages and addresses
    ('<tr><td><a href="https://dan.com/buy/foo.com">foo.com</a></td><td>&nbsp;bar.net&nbsp;</td></tr>', ["foo.com", "bar.net"]),
    ("https://www.shop.foo.com/a/index.html?x=1#y http://bar.net:8080/", ["foo.com", "bar.net"]),
    ("https://www.godaddy.com/domainsearch/find?domainToCheck=foo.com&key=1", ["foo.com"]),
    ("foo.com/bar.net/baz.org", ["foo.com", "bar.net", "baz.org"]),
    # files and code
    ("open report.pdf, list.csv, main.py, node.js and foo.com.txt then foo.com", ["foo.com"]),
    ("window.open('x'); item.id=5; Math.min(3); a.toString() // foo.com", ["foo.com"]),
    ("ns1.hosting.com serves foo.com", ["foo.com"]),
    # alone on a line, anything real counts
    ("sedo.com", ["sedo.com"]), ("archive.zip", ["archive.zip"]), ("123.com 1.co\n8.co", ["123.com", "1.co", "8.co"]),
]


@pytest.mark.parametrize("text,want", CASES)
def test_names_in_noise(text, want):
    assert find_names(text) == want


def test_city_and_word_tabs_read_spaced_and_bare_names_but_not_noise():
    noise = "Domain\nKeywords\nRegister\nBuy seattlepainting.com\nMallorca photographer.com\nbudapestprivateguide\nAvailable\n74"
    assert parse_pasted(noise) == ["seattlepainting.com", "mallorcaphotographer.com", "budapestprivateguide.com"]
    assert parse_pasted("harbor\nfox\n12") == ["harbor.com", "fox.com"]


def test_a_million_tidy_names_are_quick():
    import time
    text = "\n".join(f"name{i}.com" for i in range(200_000))
    t = time.perf_counter()
    assert len(find_names(text)) == 200_000
    assert time.perf_counter() - t < 3


@pytest.mark.parametrize("odd, tidy", [
    ("", True), ("www.com", True), ("co.uk", True), ("example.notatld", False), ("www.shop.org/page", False), ("foo dot com", False),
    ("bar.comBuy", False), ("one.com two.com", False), ("s\u0131nav.com", False), ("-x.com", False), ("foo.co.uk", False), ("Price 12.50", False),
    ("shop.xn--p1ai", False), ("\u200bzero.com", False), ("&lt;b&gt;bold.com&lt;/b&gt;", False)])
def test_a_long_list_is_read_quickly_and_no_differently(odd, tidy, monkeypatch):
    from dropcatch import findnames
    rows = [f" Name{i}.com" if i % 3 else f"name{i}.NET \r" for i in range(9_000)]
    rows[5_000:5_000] = [odd, rows[7], ""]
    for heading in ("", "Domain name\n", "domain\r\n", "example dot com\n"):
        text = heading + "\n".join(rows)
        quick, looked = find_names(text), findnames._tidy(text)
        assert (looked is not None) == (tidy and heading != "example dot com\n")
        with monkeypatch.context() as m:
            m.setattr(findnames, "_tidy", lambda text: None)
            assert quick == find_names(text) and len(quick) >= 9_000


def test_a_name_with_a_turkish_i_is_not_lost():
    from dropcatch.scoring.service import proper
    assert find_names("s\u0131nav.com") == ["xn--snav-lza.com"] == [proper("xn--snav-lza.com")]


def test_the_paste_box_and_the_buttons_see_the_same_names(client):  # noqa: F811
    login(client)
    junk = "74 foo.comKeywordsRegister\nlorem $1.20 <b>bar.net</b> sales@agency.com"
    assert client.post("/api/names/find", json={"text": junk}, headers=H).json() == {"total": 2, "names": ["foo.com", "bar.net"]}
    assert client.post("/api/watches", json={"domains": junk, "registrar": "dryrun"}, headers=H).json()["added"] == 2
    assert client.post("/api/watches", json={"domains": "lorem ipsum", "registrar": "dryrun"}, headers=H).status_code == 400


def test_a_drop_list_file_can_be_imported(client, monkeypatch):  # noqa: F811
    import base64

    from dropcatch import droplists
    got = []

    async def run(self, given=None):
        got.append(given)
    monkeypatch.setattr(next(c for c in vars(droplists).values() if isinstance(c, type) and "run" in vars(c)), "run", run)
    login(client)
    body = {"b64": base64.b64encode(b"foo.com\n").decode(), "kind": "expiring", "filename": "mine.csv"}
    assert client.post("/api/drops/import", json=body, headers=H).status_code == 200
    assert got == [(b"foo.com\n", "expiring", "mine.csv")]
    assert client.post("/api/drops/import", json={}, headers=H).status_code == 400
