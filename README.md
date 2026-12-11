# 🏫 Nearby School Search

Find every school around an address. Enter an address and a radius, and the app searches the
area with the Google Maps Places API, then lists the schools nearest first, with ratings,
distances, websites, Facebook pages and map links.

## ✨ Features

- **Search page**: address field, a radius slider with 1, 2, 5 and 10 km presets, and an animated
  radar overlay that shows each stage of the search with a live timer.
- **Results page**: summary cards (number of schools, nearest school, average rating, schools with a
  website) and a card for each school, with filter, sort and "has website" toggle.
- **More than 60 results**: the area is split into a grid of overlapping searches, which gets past
  the Places API's 60-result limit for a single query. Duplicates are removed by `place_id`.
- **Distances from the searched address**: computed on the server with the Haversine formula and
  shown in meters under 1 km, in kilometers above. Schools outside the radius are left out.
- **Websites and Facebook pages**: taken from Place Details, and from links on the school's website.

## 🗂 Project structure

| File | Purpose |
|------|---------|
| `run-search.py` | Flask app: serves the pages and the `/run-search` endpoint |
| `search.py` | Runs the Google Maps search and writes the result files |
| `index.html` | Search page |
| `school-list.html` | Results page |
| `styles.css` | Styles shared by both pages |
| `schools.json` | Output: the schools found, nearest first |
| `search_meta.json` | Output: the address, coordinates and radius of the last search |
| `requirements.txt` | Python dependencies |

## 🔑 Google API key

Create a key in the [Google Cloud Console](https://console.cloud.google.com/) and enable the
**Geocoding API** and the **Places API** for it. The app reads the key from the
`GOOGLE_API_KEY` environment variable; never put it in the source code.

## 💻 Run locally

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

# Windows PowerShell: $env:GOOGLE_API_KEY = "your-key"
export GOOGLE_API_KEY=your-key

python run-search.py
```

Open <http://localhost:5000>.

You can also run a search from the command line:

```bash
python search.py "De La Paz, Pasig, Philippines" 5000
```

## 🔌 API

`GET /run-search?address=<address>&radius=<meters>`

The radius must be between 100 and 50,000 meters. The search can take up to 2 minutes for large
areas.

| Result | Response |
|--------|----------|
| Success | `200 {"status": "success", "count": 42}` |
| Missing parameters | `400 {"status": "error", "output": "Missing address or radius"}` |
| Search failed | `500 {"status": "error", "output": "<reason>"}` |
| Took too long | `504 {"status": "error", "output": "..."}` |

The results are written to `schools.json`. Each school looks like this:

```json
{
  "name": "Karangalan Elementary School",
  "latitude": 14.6095646,
  "longitude": 121.1062045,
  "rating": 4.5,
  "user_ratings_total": 120,
  "address": "Karangalan Drive, Cainta",
  "place_id": "ChIJ9d4Uumu4lzMRe1tRi4nQqYU",
  "distance_m": 1234,
  "website": "https://example.edu",
  "facebook": "https://facebook.com/example"
}
```

`rating`, `user_ratings_total`, `website` and `facebook` may be missing or `null`.

> **Note:** results are saved to one shared file, so the latest search replaces the previous one
> for every visitor. This suits a single user or a small team.

---

## 🚀 Deploy to a VPS (Ubuntu, Gunicorn, Nginx, Cloudflare)

### 1️⃣ System setup, clone the repo, create a virtualenv

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3 python3-venv python3-pip nginx git curl

# Optional: a deploy user
sudo adduser --disabled-password --gecos "" deploy
sudo usermod -aG sudo deploy

sudo mkdir -p /opt/schoolsearch
sudo chown $USER:$USER /opt/schoolsearch
git clone REPLACE_WITH_YOUR_REPO_URL /opt/schoolsearch
cd /opt/schoolsearch

python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

The service user must be able to write `schools.json` and `search_meta.json` in this folder.

### 2️⃣ Store the API key in an environment file

```bash
sudo tee /etc/schoolsearch.env > /dev/null <<'EOF'
GOOGLE_API_KEY=REPLACE_WITH_YOUR_GOOGLE_API_KEY
EOF
sudo chmod 600 /etc/schoolsearch.env
```

### 3️⃣ Create a systemd service for Gunicorn

```bash
sudo nano /etc/systemd/system/schoolsearch.service
```

```ini
[Unit]
Description=SchoolSearch Gunicorn Service
After=network.target

[Service]
User=deploy
Group=www-data
EnvironmentFile=/etc/schoolsearch.env
WorkingDirectory=/opt/schoolsearch
ExecStart=/opt/schoolsearch/.venv/bin/gunicorn --workers 3 --timeout 150 --bind 127.0.0.1:8000 run-search:app
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Adjust `User`, `WorkingDirectory` and the venv path if needed. `--timeout 150` lets long
searches finish (the search itself stops after 120 seconds).

### 4️⃣ Start and enable the service

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now schoolsearch.service
sudo systemctl status schoolsearch.service
```

### 5️⃣ Configure Nginx as a reverse proxy

```bash
sudo nano /etc/nginx/sites-available/schoolsearch
```

```nginx
server {
    listen 80;
    server_name your_domain_name.com;

    location / {
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_pass http://127.0.0.1:8000;
        proxy_read_timeout 150;
    }
}
```

```bash
sudo ln -s /etc/nginx/sites-available/schoolsearch /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl restart nginx
```

### 6️⃣ Cloudflare DNS

Add a record pointing your domain at the server:

| Type | Name | Content | Proxy status |
|------|------|---------|--------------|
| A | `your_domain_name.com` (or a subdomain) | your VPS IP address | DNS only (grey cloud) until the certificate is issued |

### 7️⃣ TLS certificate (Certbot)

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d your_domain_name.com
```

Follow the prompts to switch the site to HTTPS.

### 8️⃣ Optional: Cloudflare proxy

After the certificate is issued:

- Turn on the orange cloud (proxy).
- Set SSL/TLS mode to **Full (strict)**.

If HTTP renewal then fails, switch back to DNS only, or use a DNS challenge through the
Cloudflare API.

### 9️⃣ Firewall (UFW)

```bash
sudo ufw allow OpenSSH
sudo ufw allow 'Nginx Full'
sudo ufw enable
sudo ufw status
```

### 🔟 Check the deployment

Open `https://your_domain_name.com/` and check that:

- the search page loads,
- a search completes and shows the number of schools found,
- the results page lists the schools with distances.

### 🔄 Certificate renewal

Certbot renews automatically with a systemd timer. To test renewal:

```bash
sudo certbot renew --dry-run
```

## 🛠 Troubleshooting

| Problem | Fix |
|---------|-----|
| "GOOGLE_API_KEY environment variable is not set" | Set the variable, or check `EnvironmentFile` in the service |
| "Could not geocode the address" | Make the address more specific, or check that the Geocoding API is enabled |
| No schools found | Try a larger radius, and check that the Places API is enabled and billing is on |
| Search times out | Use a smaller radius: large areas need many grid searches |
| Logs | `sudo journalctl -u schoolsearch.service -f` |

## 📄 License

See [LICENSE](LICENSE).
