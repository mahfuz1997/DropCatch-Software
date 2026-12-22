import asyncio
import json
import time

import pytest
import respx
from conftest import FakePool, FakeReg, NullNotifier
from httpx import Response

from dropcatch.jobs import Watcher, buttons_for
from dropcatch.money import Spending
from dropcatch.notify import TELEGRAM_API, Notifier
from dropcatch.registrars.base import CAUGHT, ERROR
from dropcatch.telegram_bot import TelegramBot

TOKEN = "123456789:" + "A" * 35
API = f"{TELEGRAM_API}/bot{TOKEN}"


@pytest.fixture
def tg(db):
    db.set_setting("telegram", {"bot_token": TOKEN, "chat_id": "77", "enabled": True, "buttons": True})
    db.x("INSERT INTO accounts(registrar, config, enabled) VALUES ('godaddy', '{}', 1)")
    db.x("INSERT INTO watches(domain, registrar, mode, status) VALUES ('a.com', 'godaddy', 'notify', 'available')")
    reg = FakeReg("godaddy", (CAUGHT,), price=11.08)
    stops = []

    async def stop():
        stops.append(1)
        db.set_setting("spending", {**db.setting("spending"), "stopped": True})
        Spending.of(db).fresh()
    bot = TelegramBot(db, Watcher(db, FakePool([reg]), NullNotifier(), None, None), Notifier(db), stop)
    with respx.mock(assert_all_called=False) as m:
        for name in ("sendMessage", "editMessageReplyMarkup", "answerCallbackQuery"):
            m.post(f"{API}/{name}", name=name).mock(return_value=Response(200, json={"ok": True, "result": {}}))
        bot.m, bot.reg, bot.stops = m, reg, stops
        yield bot


def data(bot, i, row=0):
    return buttons_for(bot.db.one("SELECT * FROM watches"))[row][i][1]


def q(d, chat=77, who=77):
    return {"id": "1", "data": d, "from": {"id": who}, "message": {"message_id": 5, "chat": {"id": chat}}}


def last(bot, name="editMessageReplyMarkup"):
    return json.loads(bot.m[name].calls.last.request.content)


async def test_buying_takes_two_presses_and_shows_the_price(tg):
    text = await tg.press(q(data(tg, 0)))
    assert "$11.08" in text and "a.com" in text and not tg.reg.calls
    yes = last(tg)["reply_markup"]["inline_keyboard"][0][0]
    assert yes["text"] == "Yes, register for $11.08"
    assert await tg.press(q(yes["callback_data"])) == "Registered" and tg.reg.calls == 1
    assert tg.db.one("SELECT status FROM watches")["status"] == "secured"
    assert "already" in await tg.press(q(data(tg, 0))) and tg.reg.calls == 1


async def test_only_your_own_chat_can_press(tg):
    for chat, who in ((77, 5), (5, 5), (-100, 77)):
        assert await tg.press(q("x", chat, who)) == "This isn't your bot."
        assert await tg.press(q(data(tg, 1), chat, who)) == "This isn't your bot."
    assert not tg.stops and tg.db.one("SELECT 1 FROM watches")


async def test_an_old_or_repeated_yes_buys_nothing(tg):
    ref = data(tg, 0)[2:]
    assert "too long ago" in await tg.press(q("y:" + ref))  # the app was restarted in between
    await tg.press(q("r:" + ref))
    tg._asked[ref] = time.monotonic() - 400
    assert "too long ago" in await tg.press(q("y:" + ref))
    await tg.press(q("r:" + ref))
    await tg.press(q("c:" + ref))
    assert "too long ago" in await tg.press(q("y:" + ref)) and not tg.reg.calls
    tg.db.x("UPDATE watches SET domain='other.com'")  # the number now belongs to another name
    assert "no longer" in await tg.press(q("r:" + ref))


async def test_skip_stop_and_a_refusal(tg):
    tg.reg.outcomes = [ERROR]
    ref = data(tg, 0)[2:]
    await tg.press(q("r:" + ref))
    assert await tg.press(q("y:" + ref)) == "Not registered"
    assert "a.com was not registered" in last(tg, "sendMessage")["text"]
    assert await tg.press(q(data(tg, 0, row=1))) == "Stopped" and tg.stops
    await tg.press(q("r:" + ref))
    await tg.press(q("y:" + ref))
    assert tg.reg.calls == 1 and "stopped" in last(tg, "sendMessage")["text"]  # the stop button wins over a press
    assert await tg.press(q(data(tg, 1))) == "Skipped" and not tg.db.one("SELECT 1 FROM watches")


async def test_alerts_carry_buttons_only_in_a_private_chat_that_wants_them(tg):
    b = [[("Register", "r:1:ab")]]
    await tg.notifier.send("available", "s", "b", buttons=b)
    assert last(tg, "sendMessage")["reply_markup"] == {"inline_keyboard": [[{"text": "Register", "callback_data": "r:1:ab"}]]}
    for change in ({"buttons": False}, {"chat_id": "-100123"}):
        tg.db.set_setting("telegram", {**tg.db.setting("telegram"), "buttons": True, "chat_id": "77", **change})
        await tg.notifier.send("available", "s", "b", buttons=b)
        assert "reply_markup" not in last(tg, "sendMessage") and not tg.on()


async def test_polling_moves_on_and_a_second_reader_is_named(tg):
    r = tg.m.post(f"{API}/getUpdates").mock(side_effect=[
        Response(200, json={"ok": True, "result": [{"update_id": 9, "message": {"chat": {"id": 77, "first_name": "Me"}}},
                                                   {"update_id": 10, "callback_query": q("x")}]}),
        Response(409, json={"ok": False, "description": "Conflict"})])
    assert await tg.poll() == 2
    await asyncio.gather(*tg._tasks)
    assert tg.stops and tg.last_chat == (TOKEN, {"chat_id": "77", "name": "Me"})
    with pytest.raises(RuntimeError, match="another copy"):
        await tg.poll()
    assert json.loads(r.calls.last.request.content)["offset"] == 11
