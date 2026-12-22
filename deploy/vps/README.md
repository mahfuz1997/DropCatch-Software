# Run DropCatch on a VPS (optional)

This is an **extra way** to run DropCatch: on your own server, open in any browser, running around the clock. The desktop app stays exactly as it is. Nothing in `dropcatch/` changes. Everything for the server lives in this folder:

| File | What it does |
|---|---|
| `vps_server.py` | Starts the normal app with server safeguards around it (see below) |
| `Dockerfile`, `docker-compose.yml` | Builds the app and runs it behind Caddy, which gets the HTTPS certificate automatically |
| `Caddyfile` | HTTPS settings |
| `install.sh` | One-command setup on Ubuntu or Debian |
| `update.sh` | Backup, pull the latest code, rebuild |
| `dropcatch.service` | Run it with systemd instead of Docker |

## What changes on a server

`vps_server.py` wraps the unchanged app and adds the following:

- **No first-run page on the internet.** On the desktop the first visitor creates the admin. On a server that would let a stranger claim it, so the setup form is blocked. Create the admin from the server's command line instead.
- **Slows down password guessing.** After 5 wrong logins from one address in 15 minutes, or 30 in total, logins pause for 15 minutes.
- **HTTPS-only cookie** and browser security headers.
- `/healthz` for Docker health checks and uptime monitors.
- `backup` command: a safe copy of the live database.

## Quick setup (Docker, recommended)

You need:
- a VPS with Ubuntu 22.04+ or Debian 12+ (1 CPU and 1 GB RAM work; 2 GB+ for million-name lists);
- a domain or subdomain whose DNS **A record** points at the VPS.

```bash
git clone https://github.com/mahfuz1997/DropCatch-Software.git
```

```bash
cd DropCatch-Software/deploy/vps
```

```bash
sudo ./install.sh
```

The installer:
1. installs Docker if it's missing;
2. asks for your domain and email;
3. opens ports 80 and 443 if `ufw` is on;
4. builds and starts the app;
5. sets up a daily backup;
6. asks you to choose the admin username and password.

When it finishes, open `https://your-domain` and sign in.

### By hand

```bash
cp .env.example .env
```

Edit `.env` to set DOMAIN and EMAIL, then:

```bash
docker compose up -d --build
```

```bash
docker compose exec dropcatch python /app/vps_server.py admin
```

## Everyday commands (run in `deploy/vps`)

| Task | Command |
|---|---|
| Reset the admin password, or create the admin | `docker compose exec dropcatch python /app/vps_server.py admin` |
| See the logs | `docker compose logs -f dropcatch` |
| Back up now | `docker compose exec dropcatch python /app/vps_server.py backup /data/backups` |
| Update to the latest version | `sudo ./update.sh` |
| Stop / start | `docker compose stop` / `docker compose start` |

## Your data

All of it lives in `deploy/vps/data/` on the VPS:

- `dropcatch.db`: settings, registrar keys, watchlists, history.
- `backups/`: daily copies at 03:17, with the newest 14 kept.
- `sales/`: put your private NameBio or other sales CSVs here (the same files the private desktop build uses). They stay on your server and are never part of the repository or the Docker image.

Copy `data/backups/` off the server from time to time. To move from the desktop app, stop it, copy its database file to `data/dropcatch.db`, then run `docker compose restart dropcatch`.

## Run it from your PC

The desktop app can manage this server, so you don't need its web page every day:

1. On the server's web page, add your registrar accounts under **Registrar accounts**. Registrars that check IP addresses need the server's address on their allow list.
2. Open **My server** there and press **Create link key**. Copy the key; it is shown once.
3. On your PC open **My server**, enter `https://your-domain` and the key, and press **Link**.

You can now move names to the server from Auto-register or by pasting them. The server watches and buys them with its own accounts and spending limits, and the PC stops watching them. What the server buys is added to the PC's portfolio and counts towards the PC's limits too. **Stop all buying** on the PC also stops the server.

The key can't read registrar accounts, change settings or sign in to the web page. To cut the link, press **Remove key** on the server.

## Small servers

Scoring a million names uses every CPU core, about 300 MB of RAM each. On a small VPS, limit it in `.env`, then run `docker compose up -d`:

```
DROPCATCH_WORKERS=1
```

## Without Docker (systemd)

```bash
sudo useradd --system --home /var/lib/dropcatch --create-home dropcatch
```

```bash
sudo git clone https://github.com/mahfuz1997/DropCatch-Software.git /opt/dropcatch/src
```

```bash
sudo python3 -m venv /opt/dropcatch/venv && sudo /opt/dropcatch/venv/bin/pip install /opt/dropcatch/src
```

```bash
sudo cp /opt/dropcatch/src/deploy/vps/dropcatch.service /etc/systemd/system/ && sudo systemctl enable --now dropcatch
```

```bash
sudo -u dropcatch /opt/dropcatch/venv/bin/python /opt/dropcatch/src/deploy/vps/vps_server.py --db /var/lib/dropcatch/dropcatch.db admin
```

The app then listens on `127.0.0.1:3000` only. Put Caddy or nginx in front of it for HTTPS; the `Caddyfile` here works with `reverse_proxy 127.0.0.1:3000`.

## Tests

From the repository root:

```bash
python -m pytest deploy/vps
```
