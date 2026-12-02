# CROUS Bot

Watches [trouverunlogement.lescrous.fr](https://trouverunlogement.lescrous.fr) and sends an email when a new student housing listing shows up for your searches.

Every few minutes it fetches all result pages, compares them with the last check, and emails only the new listings. If the site is down or the page looks wrong, it skips the check instead of treating it as "no listings".

## Setup

```bash
cp .env.example .env   # add your search URLs and Gmail app password
```

**Docker**

```bash
docker compose up -d
```

**Linux server (systemd)**

```bash
sudo ./deploy/install.sh
```

**Locally**

```bash
pip install -r requirements.txt
python -m crous_bot --dry-run   # show current listings, send nothing
python -m crous_bot
```

Other flags: `--once`, `--check`, `--test-email`.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```
