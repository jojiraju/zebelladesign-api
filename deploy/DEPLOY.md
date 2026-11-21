# Deploying Zebella to the VPS

The backend, database, admin panel and uploaded images all run on one server under Docker Compose. Caddy handles HTTPS automatically.

## What you need first

- An Ubuntu LTS VPS and a domain name.
- Two DNS `A` records pointing at the server: one for the panel and one for the API (for example `admin.yourdomain.com` and `api.yourdomain.com`).
- An SSH key. Use a key rather than a password, and never share the root password.
- Somewhere off the server for backups, such as Backblaze B2 or an S3 bucket.

## 1. Prepare the server

On your computer, create a key if you don't have one, then copy it to the server:

```bash
ssh-keygen -t ed25519
ssh-copy-id root@YOUR_SERVER_IP
```

On the server, create a user, install Docker and open only the ports the site needs:

```bash
adduser zebella
usermod -aG sudo zebella
rsync -a ~/.ssh /home/zebella/ && chown -R zebella:zebella /home/zebella/.ssh
curl -fsSL https://get.docker.com | sh
usermod -aG docker zebella
ufw allow OpenSSH && ufw allow 80 && ufw allow 443 && ufw enable
```

Once you've confirmed `ssh zebella@YOUR_SERVER_IP` works, turn off password logins by setting `PasswordAuthentication no` in `/etc/ssh/sshd_config` and running `sudo systemctl restart ssh`.

## 2. Get the code and configure it

```bash
sudo mkdir -p /srv/zebella && sudo chown zebella /srv/zebella
cd /srv/zebella
git clone YOUR_API_REPO_URL api
git clone YOUR_PANEL_REPO_URL panel
cp api/deploy/.env.example api/deploy/.env
chmod 600 api/deploy/.env
nano api/deploy/.env
```

Set the domains and generate the secrets:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(50))"
```

Node.js is needed to build the panel (`sudo apt install nodejs npm`, version 20 or newer).

## 3. First deploy

```bash
cd /srv/zebella/api/deploy
PANEL_DIR=/srv/zebella/panel ./deploy.sh
docker compose run --rm api python manage.py create_admin --email you@yourdomain.com --name "Your Name"
```

Open the panel address and sign in. Use `./deploy.sh` for later updates, adding `PANEL_DIR=...` when the panel changed.

## 4. Backups

Set up an rclone destination, and put its name in `BACKUP_REMOTE` in `deploy/.env` (for example `b2:zebella-backups`):

```bash
docker run --rm -it -v ~/.config/rclone:/config/rclone rclone/rclone:1 config
```

Add the nightly backup and the disk alert with `crontab -e`:

```cron
30 2 * * * /srv/zebella/api/deploy/backup.sh >> /srv/zebella/backup.log 2>&1
0 * * * * /srv/zebella/api/deploy/disk_alert.sh >> /srv/zebella/disk.log 2>&1
*/5 * * * * cd /srv/zebella/api/deploy && docker compose exec -T api python manage.py expire_holds >> /srv/zebella/holds.log 2>&1
```

The last line returns stock held by unpaid website orders after 30 minutes.

Run `./backup.sh` once by hand and check the files arrived. **Test a restore before relying on it.**

### Restoring

```bash
docker compose exec -T db pg_restore -U zebella -d zebella --clean --if-exists < db-STAMP.dump
docker compose exec -T api tar -C /app/media -xzf - < media-STAMP.tar.gz
```

## 5. Razorpay

Add test keys to `deploy/.env`, run `docker compose up -d api`, and try a refund on a test order. Switch to live keys only after that works.

In the Razorpay dashboard, add a webhook to `https://<API_DOMAIN>/api/store/payments/razorpay-webhook` for the events `payment.authorized`, `payment.captured`, `order.paid` and `payment.failed`, and copy its secret into `RAZORPAY_WEBHOOK_SECRET`. Without it, a payment is only confirmed if the shopper's browser reports back.

## Moving images to S3 later

1. Create a bucket and an IAM user that can only access it. Make `media` objects publicly readable, or put CloudFront in front.
2. Copy the files: `docker compose run --rm -v zebella_media:/m rclone/rclone:1 sync /m s3remote:BUCKET`, with the rclone config mounted.
3. Set `STORAGE_BACKEND=s3`, `AWS_STORAGE_BUCKET_NAME`, `AWS_S3_REGION_NAME`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` and the new `MEDIA_BASE_URL` in `deploy/.env`.
4. Run `docker compose up -d api`, upload one image in the panel, and confirm it appears.
5. Sync once more to catch anything uploaded in between. Keep the local files until you're sure.

The database stores only file paths, so no data needs changing.

## Useful commands

```bash
docker compose ps
docker compose logs -f api
docker compose exec db psql -U zebella zebella
```
