"""Atom's portfolio file, read into the Portfolio. Every name and figure here is made up."""
import pytest
from fastapi.testclient import TestClient

from dropcatch import books
from dropcatch.web.app import create_app

HEAD = ("Domain,Status,Bucket,Registrar,Acquired,Purchase price,Purchase fees,Renewals paid,Other costs,Cost basis,Total invested,Yearly renewal,Expiry,"
        "List price,Estimated value,Sold,Sale price,Selling fees,Lease received,Profit,ROI %,Days held,Tags,Notes")
HELD = "greenlamp.com,held,default,Spaceship,2026-09-01,10,1.5,9,0.5,11.5,21,11.19,2027-09-01,4988,,,0,0,0,,,114,,"
SOLD = "tinyboat.com,sold,default,GoDaddy,2026-10-01,9.08,0,0,0,9.08,9.08,12,2027-10-01,499,,2026-12-15,65,6.5,0,49.42,544,75,,"
OTHER = 'bluestone.net,held,Best,Dominet (HK),2026-11-02,13,0,0,0,13,13,,,,,,0,0,0,,,52,"short, brand","Asked, twice"'


def csv(*lines):
    return "\ufeff" + "\n".join([HEAD, *lines])


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(str(tmp_path / "b.db"), start_services=False)) as c:
        c.post("/api/auth/setup", json={"username": "admin", "password": "correct horse"})
        c.headers["x-requested-with"] = "dropcatch"
        yield c


def put(c, text, domains=None):
    return c.post("/api/portfolio/atom", json={"text": text, **({"domains": domains} if domains is not None else {})})


def mine(c):
    return {r["domain"]: r for r in c.get("/api/portfolio").json()["rows"]}


def test_every_column_lands_in_its_place(client):
    text = csv(HELD, SOLD, OTHER)
    seen = put(client, text).json()
    assert (seen["new"], seen["bad"], len(mine(client))) == (3, [], 0)  # a look changes nothing
    assert put(client, text, [r["domain"] for r in seen["rows"]]).json() == {"added": 3, "updated": 0, "same": 0}
    r = mine(client)
    a, b, c = r["greenlamp.com"], r["tinyboat.com"], r["bluestone.net"]
    assert (a["status"], a["registrar"], a["cost"], a["renewals"], a["paid"], a["renewal"], a["asking"]) == ("owned", "spaceship", 12, 9, 21, 11.19, 4988)
    assert a["registered_at"][:10] == "2026-09-01" and a["expires"][:10] == "2027-09-01" and a["score"] is not None and a["asking_since"]
    assert (b["status"], b["registrar"], b["sold_price"], b["sold_at"][:10], b["profit"]) == ("sold", "godaddy", 58.5, "2026-12-15", 49.42)  # as Atom counts it
    assert (c["registrar"], c["notes"], c["expires"], c["asking"]) == ("Dominet (HK)", "Asked, twice\nTags: short, brand\nBest", None, None) and c["renewal"]
    assert client.get("/api/portfolio/report").json()["sales"][0]["profit"] == 49.42
    assert client.get("/api/summary").json()["spending"]["day_names"] == 0  # not bought by the app: no limit is used up


def test_again_changes_nothing_and_blanks_never_erase(client):
    put(client, csv(HELD), ["greenlamp.com"])
    again = put(client, csv(HELD)).json()["rows"][0]
    assert (again["have"], again["changes"], again["older"]) == ("owned", [], False)
    assert put(client, csv(HELD), ["greenlamp.com"]).json() == {"added": 0, "updated": 0, "same": 1}
    pid = mine(client)["greenlamp.com"]["id"]
    client.patch(f"/api/portfolio/{pid}", json={"notes": "mine", "floor": 3000})
    bare = "greenlamp.com,held,default,,,0,0,0,0,0,0,,,2500,,,0,0,0,,,,,"
    assert put(client, csv(bare)).json()["rows"][0]["changes"] == ["asking"]
    put(client, csv(bare), ["greenlamp.com"])
    r = mine(client)["greenlamp.com"]
    assert (r["asking"], r["floor"], r["notes"], r["registrar"], r["cost"], r["renewals"]) == (2500, None, "mine", "spaceship", 12, 9)


def test_a_file_older_than_your_sale_is_pointed_out(client):
    put(client, csv(HELD), ["greenlamp.com"])
    client.patch(f"/api/portfolio/{mine(client)['greenlamp.com']['id']}", json={"status": "sold", "sold_price": 900})
    assert put(client, csv(HELD)).json()["rows"][0]["older"]
    put(client, csv(HELD, SOLD), ["tinyboat.com"])  # only what was chosen
    assert mine(client)["greenlamp.com"]["sold_price"] == 900


def test_lines_that_make_no_sense_are_left_out_and_named():
    got = books.read(csv(HELD, HELD, "not a name,held", "a-b.com,on the moon", "c-d.com,held,,,12/13/2026", "e-f.com,held,,,,ten", 'g-h.com,held,,,2026-01-02,"$1,250.00"'))
    assert [r["domain"] for r in got["rows"]] == ["greenlamp.com", "g-h.com"] and got["rows"][1]["cost"] == 1250
    assert [b["why"] for b in got["bad"]] == ["in the file twice", "not a domain name", "unknown status on the moon",
                                              "acquired: 12/13/2026 is not a date like 2026-12-24", "purchase price: ten is not an amount"]


@pytest.mark.parametrize("text", ["", "a.com\nb.com", "Domain,Expires\na.com,2027-01-01", "\x00\x01"])
def test_another_file_is_refused(client, text):
    r = put(client, text)
    assert r.status_code == 400 and "Atom" in r.text
    assert put(client, csv(HELD), []).status_code == 400


def test_registrar_names():
    assert [books._key(n) for n in ("Dynadot", "Go Daddy", "Name.com", "Internet.bs", "DropCatch", "Sav")] == ["dynadot", "godaddy", "namecom", "internetbs", "DropCatch", "Sav"]
