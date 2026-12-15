# DropCatch Software

Track expiring domain names and register them the moment they drop.

DropCatch Software watches a list of domains, reads each one's lifecycle stage
over **RDAP**, works out when it will be deleted by the registry, and at drop
time polls availability and fires registration requests through your own
registrar accounts (Porkbun, Namecheap, GoDaddy), within a price limit you set.

## How domain drops work

| Stage | Typical length (.com/.net) | Can the owner save it? |
|---|---|---|
| Active | until expiry | yes |
| Auto-renew grace | 0–45 days | yes, renew at normal price |
| Redemption period | 30 days | yes, restore for a fee |
| **Pending delete** | **5 days** | **no: the drop date is now fixed** |
| Dropped | at the registry's daily delete batch (~19:00 UTC for Verisign) | first to register wins |

Once a domain shows `pending delete`, its drop day is certain. DropCatch reads the
RDAP `last changed` event to find when it entered that stage and schedules the
catch for 5 days later at the TLD's usual drop hour. Per-TLD timings live in
`dropcatch/lifecycle.py` (`TLD_POLICIES`) and can be tuned.

## Install

```bash
pip install -e ".[dev]"
cp dropcatch.example.toml dropcatch.toml   # then add registrar keys
```

## Usage

```bash
dropcatch check example.com               # stage, expiry and estimated drop (no DB)
dropcatch add coolname.com --max-price 15 # watch a domain
dropcatch import pending-delete.csv       # bulk add (CSV with a "domain" column, or one per line)
dropcatch refresh                         # re-read RDAP for everything watched
dropcatch list                            # watchlist sorted by drop time
dropcatch run                             # daemon: refreshes and catches automatically
dropcatch snipe coolname.com --minutes 60 # try to catch one domain right now
dropcatch log coolname.com                # every registration attempt
```

Pending-delete lists can be downloaded from your registrar or from drop-list
services and fed straight into `dropcatch import`.

## Configuration

See `dropcatch.example.toml`. Registrars are tried in the order listed.
`strategy = "parallel"` fires at every registrar at once: faster, but it can
buy the same name twice. Keys can be read from the environment with
`"env:VAR_NAME"`. Start with the `dryrun` registrar, then Namecheap's sandbox
or GoDaddy's OTE environment, before going live.

## Realistic expectations

For names with competition, the big backorder services (DropCatch.com,
SnapNames, NameJet, Dynadot backorders) usually win, because they hold
hundreds of registrar accreditations and dedicated registry connections.
A retail-API catcher like this one does well on names nobody else is
chasing, and on names in TLDs with less competition. For a contested name,
also place a backorder with one of those services.

Keep `poll_interval` within your registrar's API rate limits, and respect
the RDAP servers' limits too (`refresh_hours`).

## Project layout

```
dropcatch/
  lifecycle.py   stage classification + drop-time estimate
  rdap.py        RDAP client (IANA bootstrap + fallbacks)
  db.py          SQLite watchlist and attempt log
  catcher.py     scheduler and catch engine
  cli.py         command line
  registrars/    porkbun, namecheap, godaddy, dryrun
tests/
```

## License

MIT
