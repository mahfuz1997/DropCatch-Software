from dropcatch.choice import Choice, pick
from dropcatch.db import DB
from dropcatch.engine import RegistrarPool
from dropcatch.jobs import Watcher
from conftest import NullNotifier


def accounts(db):
    db.save_account("dynadot", {"api_key": "k"})
    db.save_account("porkbun", {"api_key": "k", "secret_key": "s"})


def tried(db, reg, tld, names, caught, ms=300, status="taken"):
    for i in range(names):
        db.log_attempt("race", 1, f"{reg}{i}.{tld}", reg, "caught" if i < caught else status, ms=ms)


def best(db, d):
    Choice.of(db).refresh()
    return Choice.of(db).explain(d.partition(".")[2])


def test_your_own_order_decides_until_there_are_results(db):
    accounts(db)
    assert best(db, "a.com")["registrar"] == "dynadot"
    tried(db, "porkbun", "com", 5, 5)  # five lucky names prove nothing
    tried(db, "dynadot", "com", 30, 1)
    assert best(db, "a.com")["registrar"] == "dynadot"


def test_the_better_record_wins_for_its_own_extension(db):
    accounts(db)
    tried(db, "dynadot", "com", 30, 10)
    tried(db, "porkbun", "com", 30, 2)
    tried(db, "dynadot", "io", 30, 1)
    tried(db, "porkbun", "io", 30, 12)
    assert best(db, "a.com")["registrar"] == "dynadot"
    b = best(db, "a.io")
    assert b["registrar"] == "porkbun" and "12 of 30 .io" in b["why"]
    assert {r["tld"]: r["registrar"] for r in Choice.of(db).table()} == {"com": "dynadot", "io": "porkbun"}


def test_a_slow_account_loses_to_a_fast_one(db):
    accounts(db)
    tried(db, "dynadot", "com", 30, 5, ms=4000)
    tried(db, "porkbun", "com", 30, 5, ms=150)
    assert best(db, "a.com")["registrar"] == "porkbun"


def test_an_account_that_refuses_everything_is_passed_over(db):
    accounts(db)
    tried(db, "dynadot", "com", 5, 0, status="error")
    b = best(db, "a.com")
    assert b["registrar"] == "porkbun" and "refused" in b["why"]


def test_off_test_and_simulated_accounts_are_not_chosen(db):
    assert best(db, "a.com")["registrar"] == "dryrun"
    db.save_account("godaddy", {"api_key": "k", "api_secret": "s", "ote": True})
    db.save_account("porkbun", {"api_key": "k", "secret_key": "s"})
    assert best(db, "a.com")["registrar"] == "porkbun"
    db.save_account("porkbun", {"api_key": "k", "secret_key": "s"}, enabled=False)
    assert best(db, "a.com")["registrar"] == "godaddy"


async def test_a_watch_can_be_saved_with_the_automatic_choice(db: DB):
    accounts(db)
    pool = RegistrarPool(db)
    Watcher(db, pool, NullNotifier(), None, None).add(["a.com"], 15, "auto")
    assert db.one("SELECT registrar FROM watches")["registrar"] == "auto"
    assert pick(db, pool, "auto", "a.com").key == "dynadot" and pool.get("auto").key == "dynadot"
    await pool.aclose()
