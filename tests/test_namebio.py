from datetime import datetime, timezone

import httpx
import pytest
import respx

from dropcatch.droplists import parse_drop_order
from dropcatch.namebio import FILES, NameBioService
from dropcatch.scoring.service import ScoreService

KEYWORDS, EXTENSIONS = FILES[0][1], FILES[1][1]
ORDER = (b"DOMAIN:EXPIRES_DATE\nGONE.COM:2026-12-20\nSECOND-DAY.NET:2026-12-22\nFIRST.COM:2026-12-21\n"
         b"NEXT.COM:2026-12-21\n")


def at(day, hour):
    return datetime(2026, 12, day, hour, tzinfo=timezone.utc)


def test_drop_order_keeps_every_coming_run_with_positions():
    assert parse_drop_order(ORDER, at(21, 4)) == {"first.com": ("2026-12-21", 1), "next.com": ("2026-12-21", 2),
                                                  "second-day.net": ("2026-12-22", 1)}
    assert parse_drop_order(ORDER, at(21, 13)) == {"second-day.net": ("2026-12-22", 1)}  # today's run is over
    assert parse_drop_order(b"domain\nlawyer.com\n", at(21, 4)) is None


@pytest.mark.asyncio
@respx.mock
async def test_update_imports_both_files_once_a_day(db):
    respx.get(KEYWORDS).mock(return_value=httpx.Response(200, text="keyword,start_sale_count,start_price_avg\n"
                                                                    "solar,10,2000\n"))
    respx.get(EXTENSIONS).mock(return_value=httpx.Response(200, text="extension,1y_sale_count,1y_price_avg\n"
                                                                     ".com,100,3000\n"))
    svc = NameBioService(db, ScoreService(db))
    assert svc.due()
    assert (await svc.update())["ok"]
    assert ScoreService(db).sales_summary() == {"keywords": 1, "extensions": 1}
    assert not svc.due()
    svc.enable(False)
    db.set_setting("namebio_state", {})
    assert not svc.due()


@pytest.mark.asyncio
@respx.mock
async def test_a_wrong_file_keeps_the_old_statistics(db):
    scores = ScoreService(db)
    scores.import_sales("keyword,start_sale_count,start_price_avg\nsolar,10,2000\n")
    respx.get(KEYWORDS).mock(return_value=httpx.Response(200, text="<html>maintenance</html>"))
    svc = NameBioService(db, scores)
    r = await svc.update()
    assert not r["ok"] and "format" in r["message"]
    assert scores.sales_summary()["keywords"] == 1
    assert not svc.due()  # tried just now
