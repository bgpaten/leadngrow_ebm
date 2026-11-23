# Panduan Deploy ke VPS / Server — Lead n Grow HQ 3D

Panduan ini membawa sistem dari laptop ke satu server Linux sampai bisa dibuka lewat
`https://office.domainanda.com`, lengkap dengan login, HTTPS, layanan otomatis jalan saat boot,
backup, dan pemantauan.

> **Status pengujian.** Langkah memakai komponen yang sudah berjalan di lokal (bridge, frontend,
> gateway Hermes). Bagian yang **belum pernah diuji** di server sungguhan ditandai **⚠ belum diuji**:
> build Docker, posting Facebook live, dan perintah `hermes gateway install` di Linux.

---

## Daftar isi
1. [Arsitektur di server](#1-arsitektur-di-server)
2. [Kebutuhan](#2-kebutuhan)
3. [Siapkan server](#3-siapkan-server)
4. [Pasang & konfigurasi Hermes](#4-pasang--konfigurasi-hermes)
5. [Pasang bridge](#5-pasang-bridge)
6. [Build frontend](#6-build-frontend)
7. [Nginx + HTTPS](#7-nginx--https)
8. [Uji end-to-end](#8-uji-end-to-end)
9. [Operasional: update, backup, log, pemantauan](#9-operasional)
10. [Alternatif: Docker Compose](#10-alternatif-docker-compose)
11. [Checklist keamanan](#11-checklist-keamanan)
12. [Troubleshooting](#12-troubleshooting)
13. [Referensi variabel lingkungan](#13-referensi-variabel-lingkungan)

---

## 1. Arsitektur di server

```
Internet ──HTTPS──▶ nginx :443 ─┬─ /            → file statis frontend (/var/www/leadngrow)
                                └─ /bridge/*    → bridge 127.0.0.1:8090  (REST + WebSocket)
                                                     │
                                                     ├─ SQLite  /opt/leadngrow/bridge/data/leadngrow.db
                                                     ├─ uploads /opt/leadngrow/bridge/data/uploads/
                                                     └─ HTTP ──▶ Hermes gateway 127.0.0.1:8080
                                                                    └─ LLM via OpenRouter (internet)
```

Prinsip penting:
- **Hanya nginx yang terbuka ke internet** (port 80/443). Bridge dan Hermes hanya mendengarkan di
  `127.0.0.1`.
- **Browser tidak pernah bicara ke Hermes.** Kunci API Hermes hanya ada di server (bridge `.env`
  dan config Hermes).
- **Bridge wajib satu proses (1 worker).** Sesi login, scheduler pemicu, dan siaran WebSocket ada
  di memori proses. Jangan jalankan `--workers 2` atau beberapa replika.

---

## 2. Kebutuhan

| Item | Minimal | Disarankan |
|---|---|---|
| OS | Ubuntu 22.04 / 24.04 LTS (64-bit) | Ubuntu 24.04 LTS |
| CPU / RAM | 2 vCPU / 4 GB | 4 vCPU / 8 GB (Hermes + OCR/vision) |
| Disk | 20 GB SSD | 40 GB SSD |
| Domain | 1 subdomain mengarah ke IP server (A record) | — |
| Akun | OpenRouter API key (model LLM Hermes) | — |
| Opsional | Meta Page ID + Page Access Token (publish Facebook live) | — |

Perangkat lunak yang akan dipasang: `git`, `python3.11+`, `nodejs 20`, `nginx`, `certbot`,
`sqlite3`, Hermes Agent.

Semua contoh di bawah memakai:
- user layanan: `leadngrow`
- folder aplikasi: `/opt/leadngrow`
- domain: `office.domainanda.com` (ganti dengan domain Anda)

---

## 3. Siapkan server

```bash
# sebagai root / sudo
apt update && apt -y upgrade
apt -y install git python3 python3-venv python3-pip nginx certbot python3-certbot-nginx sqlite3 ufw curl

# Node.js 20 (untuk build frontend)
curl -fsSL https://deb.nodesource.com/setup_20.x | bash -
apt -y install nodejs

# user khusus layanan (tanpa login shell interaktif dari luar)
adduser --disabled-password --gecos "" leadngrow
mkdir -p /opt/leadngrow && chown leadngrow:leadngrow /opt/leadngrow

# firewall: hanya SSH + web
ufw allow OpenSSH
ufw allow 'Nginx Full'
ufw --force enable
```

Ambil kode (repo ini belum punya remote — buat dulu repo privat di GitHub/GitLab, push dari laptop,
lalu):

```bash
sudo -u leadngrow git clone <URL-REPO-PRIVAT-ANDA> /opt/leadngrow
```

> Belum punya remote? Alternatif sementara: dari laptop
> `scp -r leadngrow user@server:/opt/` (lewati `frontend/node_modules`, `frontend/dist`, `bridge/data`).

---

## 4. Pasang & konfigurasi Hermes

### 4.1 Install Hermes sebagai user `leadngrow`

```bash
sudo -iu leadngrow
curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash
exec $SHELL -l          # muat PATH baru
hermes doctor           # cek instalasi
```

### 4.2 Pasang profil `leadngrow` dari repo

```bash
mkdir -p ~/.hermes/profiles/leadngrow
cp -r /opt/leadngrow/hermes-profile/* ~/.hermes/profiles/leadngrow/
cp ~/.hermes/profiles/leadngrow/.env.example ~/.hermes/profiles/leadngrow/.env
chmod 600 ~/.hermes/profiles/leadngrow/.env
```

Isi `~/.hermes/profiles/leadngrow/.env`:
```bash
OPENROUTER_API_KEY=sk-or-...        # kunci OpenRouter Anda
```

### 4.3 Kunci API server Hermes & bind ke localhost

Buat satu rahasia panjang dan **simpan**, nanti dipakai juga oleh bridge:

```bash
openssl rand -hex 32
```

Edit `~/.hermes/profiles/leadngrow/config.yaml` bagian `platforms.api_server`:

```yaml
platforms:
  api_server:
    enabled: true
    host: "127.0.0.1"          # JANGAN 0.0.0.0 di VPS
    port: 8080
    key: "<rahasia-dari-openssl>"
    streaming: true
```

```bash
chmod 600 ~/.hermes/profiles/leadngrow/config.yaml
```

Perbarui model bila perlu (config bawaan masih `anthropic/claude-3.5-sonnet`):
```bash
hermes -p leadngrow model
```

### 4.4 Batasi tool yang bisa dipakai lewat API (sangat disarankan)

Saat diuji di lokal, gateway membuka toolset bawaan (`terminal`, `code_execution`, `browser`, `file`, …)
ke siapa pun yang memegang kunci API, dengan `approval_mode: never`. Bridge hanya butuh **reasoning**,
**vision** (OCR) dan **web** (scan intel). Matikan sisanya untuk profil ini:

```bash
hermes -p leadngrow tools        # nonaktifkan terminal, code_execution, browser, delegation, cronjob, dst.
```

Lalu verifikasi (setelah gateway jalan, langkah 4.5):
```bash
curl -s -H "Authorization: Bearer <rahasia>" http://127.0.0.1:8080/v1/toolsets | python3 -m json.tool | grep -E '"name"|"enabled"'
```
Pastikan yang `enabled: true` hanya yang Anda butuhkan (minimal `vision` dan `web`).

> Catatan: toolset kustom `leadngrow-core` (plugin `leadngrow-tools`) tidak termuat di gateway saat diuji
> lokal. Ini **tidak** mengganggu: bridge memanggil `calc_margin`, `pdca_metrics`, dll. langsung dari
> `hermes-profile/skills`.

### 4.5 Jalankan gateway sebagai layanan

Uji dulu di foreground:
```bash
hermes -p leadngrow gateway run
# terminal lain:
curl -s http://127.0.0.1:8080/health      # {"status": "ok", ...}
```

Lalu jadikan layanan. **Opsi A (bawaan Hermes, ⚠ belum diuji di Linux dari proyek ini):**
```bash
hermes -p leadngrow gateway install
hermes -p leadngrow gateway start
hermes -p leadngrow gateway status
```

**Opsi B (systemd manual, deterministik)** — keluar ke root lalu buat
`/etc/systemd/system/hermes-leadngrow.service`:

```ini
[Unit]
Description=Hermes gateway (profile leadngrow)
After=network-online.target
Wants=network-online.target

[Service]
User=leadngrow
WorkingDirectory=/home/leadngrow
Environment=PATH=/home/leadngrow/.local/bin:/home/leadngrow/.hermes/bin:/usr/local/bin:/usr/bin:/bin
ExecStart=/usr/bin/env hermes -p leadngrow gateway run
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```bash
which hermes        # (sebagai leadngrow) sesuaikan PATH di unit bila lokasinya berbeda
systemctl daemon-reload
systemctl enable --now hermes-leadngrow
journalctl -u hermes-leadngrow -f
```

Pakai **salah satu** opsi saja, jangan keduanya (dua gateway akan berebut port 8080).

---

## 5. Pasang bridge

```bash
sudo -iu leadngrow
cd /opt/leadngrow
python3 -m venv .venv
.venv/bin/pip install -r bridge/requirements.txt
cp bridge/.env.example bridge/.env
chmod 600 bridge/.env
```

Isi `bridge/.env` (minimal untuk produksi):

```bash
HERMES_URL=http://127.0.0.1:8080
API_SERVER_KEY=<rahasia-yang-sama-dengan-config-Hermes>
HERMES_STAGES=3
HERMES_ENABLED=1
STAGE_DELAY=2.5

# Login — WAJIB di server. Buat kode panjang yang berbeda:
#   openssl rand -base64 18
BOS_ACCESS_CODE=<kode-bos>
STAFF_ACCESS_CODE=<kode-staf>
COOKIE_SECURE=1          # karena diakses lewat HTTPS

SCHEDULER=1              # pemicu waktu + polling API
PUBLISH_MODE=mock        # ganti ke live HANYA setelah langkah 9.6
META_PAGE_ID=
META_PAGE_TOKEN=
```

Uji cepat:
```bash
.venv/bin/python -m unittest discover -s bridge/tests -t .     # 34 tes harus OK
.venv/bin/python -m uvicorn bridge.app:app --host 127.0.0.1 --port 8090
# terminal lain:
curl -s http://127.0.0.1:8090/bridge/health
# {"bridge":"ok","authEnabled":true,"hermes":{"enabled":true,"reachable":true}}
```

`authEnabled` harus `true` dan `reachable` harus `true`. Hentikan (Ctrl+C), lalu buat layanan
`/etc/systemd/system/leadngrow-bridge.service` (sebagai root):

```ini
[Unit]
Description=Lead n Grow bridge
After=network-online.target hermes-leadngrow.service
Wants=hermes-leadngrow.service

[Service]
User=leadngrow
WorkingDirectory=/opt/leadngrow
# 1 worker saja (sesi, scheduler, websocket ada di memori).
# --proxy-headers agar rate-limit login melihat IP asli pengunjung, bukan 127.0.0.1 milik nginx.
ExecStart=/opt/leadngrow/.venv/bin/python -m uvicorn bridge.app:app \
  --host 127.0.0.1 --port 8090 --proxy-headers --forwarded-allow-ips=127.0.0.1
Restart=on-failure
RestartSec=5
# hardening dasar
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ReadWritePaths=/opt/leadngrow/bridge/data

[Install]
WantedBy=multi-user.target
```

```bash
mkdir -p /opt/leadngrow/bridge/data && chown -R leadngrow:leadngrow /opt/leadngrow/bridge/data
systemctl daemon-reload
systemctl enable --now leadngrow-bridge
journalctl -u leadngrow-bridge -f
```

> Restart bridge = semua pengguna perlu login ulang (sesi di memori). Data kampanye tetap aman di SQLite,
> dan kampanye yang sedang berjalan dilanjutkan otomatis.

---

## 6. Build frontend

Mode bridge **ditanam saat build** (variabel Vite), jadi wajib di-set ketika `npm run build`:

```bash
sudo -iu leadngrow
cd /opt/leadngrow/frontend
npm ci
npx vitest run                         # 5 tes
VITE_OFFICE_MODE=bridge npm run build  # hasil di frontend/dist
exit

# sebagai root: salin ke folder yang dilayani nginx
mkdir -p /var/www/leadngrow
rsync -a --delete /opt/leadngrow/frontend/dist/ /var/www/leadngrow/
```

> Lupa `VITE_OFFICE_MODE=bridge` → aplikasi berjalan dalam **mode MOCK** (tanda "○ MOCK" di kanan atas)
> dan tidak menyentuh data asli. Build ulang dengan variabel tersebut.

---

## 7. Nginx + HTTPS

Buat `/etc/nginx/sites-available/leadngrow`:

```nginx
server {
    listen 80;
    server_name office.domainanda.com;

    root /var/www/leadngrow;
    index index.html;

    # tabel besar diunggah per potongan 5 MB; dokumen/gambar sebagai JSON base64 (maks 5 MB ≈ 7 MB body)
    client_max_body_size 8m;

    add_header X-Content-Type-Options nosniff always;
    add_header X-Frame-Options SAMEORIGIN always;
    add_header Referrer-Policy same-origin always;

    location /bridge/ {
        proxy_pass http://127.0.0.1:8090;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;       # WebSocket /bridge/ws
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 300s;                      # run Hermes (OCR, scan web, chat) bisa lama
    }

    location /assets/ {
        expires 30d;
        add_header Cache-Control "public, immutable";
    }

    location / {
        try_files $uri /index.html;
    }
}
```

```bash
ln -s /etc/nginx/sites-available/leadngrow /etc/nginx/sites-enabled/
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx

# HTTPS gratis Let's Encrypt (otomatis menambah blok 443 + redirect)
certbot --nginx -d office.domainanda.com --redirect
systemctl list-timers | grep certbot      # perpanjangan otomatis
```

---

## 8. Uji end-to-end

Jalankan berurutan; semua harus lolos sebelum dipakai tim.

| # | Uji | Hasil yang diharapkan |
|---|---|---|
| 1 | `curl -s https://office.domainanda.com/bridge/health` | `"authEnabled": true`, `"reachable": true` |
| 2 | `curl -s -o /dev/null -w "%{http_code}" https://office.domainanda.com/bridge/snapshot` | `401` (belum login) |
| 3 | `curl -s -o /dev/null -w "%{http_code}" http://<IP-server>:8080/health` dari laptop | gagal/timeout (Hermes tidak terbuka) |
| 4 | Buka situs di browser | Layar login |
| 5 | Login dengan kode staf | Kantor 3D tampil, kanan atas "● BRIDGE", chip "Staf" |
| 6 | Klik tombol **▶ DEMO 3 JALUR** | 3 kampanye berjalan; 1 ditolak di Tahap 5 (diskon 35%), 2 menunggu di baki Bos |
| 7 | Buka **⚑ APPROVAL** sebagai staf | Kartu tampil tanpa tombol keputusan |
| 8 | Logout → login kode Bos → tanda tangani 1 kampanye | Lanjut Tahap 7–9 → DONE, stempel SELESAI |
| 9 | Tab **DATA** → upload CSV stok (kolom SKU, Stok, HPP, Harga) | Terparsing, akurasi skema tampil, kampanye otomatis dibuat (pemicu data-masuk) |
| 10 | Upload foto/gambar tabel stok | "OCR berjalan…" → tabel terbaca (30–90 dtk) |
| 11 | `systemctl restart leadngrow-bridge` | Browser minta login ulang; kampanye tetap ada |
| 12 | `sudo reboot` | Semua layanan hidup lagi otomatis |

---

## 9. Operasional

### 9.1 Update aplikasi
```bash
sudo -iu leadngrow
cd /opt/leadngrow && git pull
.venv/bin/pip install -r bridge/requirements.txt
.venv/bin/python -m unittest discover -s bridge/tests -t .
cd frontend && npm ci && VITE_OFFICE_MODE=bridge npm run build && exit
sudo rsync -a --delete /opt/leadngrow/frontend/dist/ /var/www/leadngrow/
sudo systemctl restart leadngrow-bridge
```

> M6d menambah dependensi **Pillow** (untuk mengukur palet warna desain) — sudah tercakup oleh
> `pip install -r bridge/requirements.txt` di atas. Gambar AI pada banner memakai tool `image_generate` Hermes; tool itu
> butuh penyedia gambar (mis. `FAL_KEY`) yang diatur admin di konfigurasi Hermes. Tanpa itu banner tetap dibuat
> sebagai draf layout. Berkas banner disimpan di `bridge/data/design/` (ikut dicadangkan bersama `bridge/data/`).
Jika skill di `hermes-profile/skills` berubah, bridge langsung memakainya setelah restart. Jika
`hermes-profile/config.yaml` berubah, salin manual ke `~/.hermes/profiles/leadngrow/` (jangan menimpa
`key` dan `.env` Anda) lalu restart gateway.

### 9.2 Backup harian
Data yang wajib dibackup: `bridge/data/leadngrow.db` (kampanye, sumber data, token API, aturan pemicu,
riwayat) dan `bridge/data/uploads/` (berkas asli PDF/gambar).

`/etc/cron.daily/leadngrow-backup` (chmod +x):
```bash
#!/bin/sh
set -e
D=/var/backups/leadngrow; mkdir -p $D
STAMP=$(date +%F)
sqlite3 /opt/leadngrow/bridge/data/leadngrow.db ".backup '$D/leadngrow-$STAMP.db'"
tar -czf $D/uploads-$STAMP.tgz -C /opt/leadngrow/bridge/data uploads 2>/dev/null || true
chmod 600 $D/*
find $D -type f -mtime +14 -delete
```
Salin `/var/backups/leadngrow` ke penyimpanan di luar server (mis. object storage) secara berkala.
**Backup berisi token API** → perlakukan sebagai rahasia.

Restore:
```bash
systemctl stop leadngrow-bridge
cp /var/backups/leadngrow/leadngrow-YYYY-MM-DD.db /opt/leadngrow/bridge/data/leadngrow.db
chown leadngrow:leadngrow /opt/leadngrow/bridge/data/leadngrow.db
systemctl start leadngrow-bridge
```

### 9.3 Log
```bash
journalctl -u leadngrow-bridge -f          # bridge (pipeline, ingest, OCR, login)
journalctl -u hermes-leadngrow -f          # gateway Hermes
tail -f /var/log/nginx/access.log /var/log/nginx/error.log
```

### 9.4 Pemantauan
- `GET /bridge/health` tanpa login: status bridge + apakah Hermes terjangkau. Cocok untuk
  UptimeRobot/BetterStack (cek kata `"reachable":true`).
- Setelah login, endpoint yang sama memberi detail: uptime, scheduler, mode publish, jumlah kampanye per
  status, 10 galat terakhir. Di UI muncul sebagai **⚠ HERMES OFF** / **✕ n galat** di top bar.

### 9.5 Zona waktu
Pemicu waktu memakai **WIB (UTC+7)** di dalam bridge, tidak bergantung zona waktu server. Tetap
disarankan `timedatectl set-timezone Asia/Jakarta` agar log mudah dibaca.

### 9.6 Mengaktifkan publish Facebook (⚠ belum diuji ke Page sungguhan)
1. Buat Meta App, dapatkan **Page Access Token** jangka panjang dengan izin `pages_manage_posts`.
2. Isi `META_PAGE_ID`, `META_PAGE_TOKEN`, set `PUBLISH_MODE=live` di `bridge/.env`.
3. `systemctl restart leadngrow-bridge`, cek `/bridge/health` (login) → `publish.channels.facebook = "siap"`.
4. Uji dengan **Page uji** dulu. Instagram, TikTok, WhatsApp masih tercatat "dilewati" (adapter belum ada).

---

## 10. Alternatif: Docker Compose

⚠ **Belum diuji build/run** (file valid menurut `docker compose config`). Hermes tetap dipasang di host
(langkah 4). Container tidak bisa menjangkau `127.0.0.1` host, jadi pilih salah satu:

- **Paling sederhana:** jangan pakai Docker untuk bridge — ikuti langkah 5–7 (direkomendasikan).
- **Atau** ikat Hermes ke alamat bridge Docker (mis. `host: "172.17.0.1"`) dan tetap tutup port 8080 di
  firewall, lalu:

```bash
cd /opt/leadngrow
cp bridge/.env.example bridge/.env   # isi seperti langkah 5, HERMES_URL diatur compose
HERMES_URL=http://host.docker.internal:8080 docker compose up -d --build
# frontend (nginx dalam container) di :3000 → pasang nginx host + certbot di depannya (langkah 7,
# dengan proxy_pass http://127.0.0.1:3000 untuk semua path).
```

Data bridge tersimpan di volume `bridge-data`. Backup dengan
`docker compose exec bridge python -c "import sqlite3;s=sqlite3.connect('/app/bridge/data/leadngrow.db');d=sqlite3.connect('/app/bridge/data/backup.db');s.backup(d)"`.

---

## 11. Checklist keamanan

- [ ] `BOS_ACCESS_CODE` & `STAFF_ACCESS_CODE` terisi, panjang, berbeda, dibagikan lewat kanal privat.
- [ ] `COOKIE_SECURE=1` dan situs hanya bisa diakses lewat HTTPS.
- [ ] Hermes `host: "127.0.0.1"`, port 8080 tidak terbuka (`ufw status` hanya SSH + Nginx).
- [ ] Kunci API Hermes baru (bukan kunci demo dari laptop), sama di config Hermes dan `bridge/.env`.
- [ ] `chmod 600` untuk `bridge/.env`, `~/.hermes/profiles/leadngrow/.env`, `config.yaml`, backup.
- [ ] Toolset Hermes untuk API dibatasi (langkah 4.4), terutama `terminal` & `code_execution`.
- [ ] Bridge dijalankan dengan `--proxy-headers --forwarded-allow-ips=127.0.0.1` (rate-limit login benar).
- [ ] `PUBLISH_MODE=mock` sampai publish diuji di Page uji.
- [ ] Backup harian berjalan & sudah dicoba restore.
- [ ] Token API sumber data tersimpan **tidak terenkripsi** di SQLite → batasi akses server & backup.
- [ ] SSH: login kunci saja (`PasswordAuthentication no`), update keamanan otomatis (`unattended-upgrades`).

---

## 12. Troubleshooting

| Gejala | Penyebab umum | Solusi |
|---|---|---|
| Kanan atas "○ MOCK" | Frontend dibuild tanpa `VITE_OFFICE_MODE=bridge` | Build ulang (langkah 6) |
| "✕ BRIDGE OFFLINE" | Bridge mati / nginx tidak mem-proxy WebSocket | `systemctl status leadngrow-bridge`; cek header `Upgrade`/`Connection` di nginx |
| "⚠ HERMES OFF" | Gateway mati, kunci salah, atau `HERMES_URL` keliru | `curl 127.0.0.1:8080/health`; samakan `API_SERVER_KEY` dengan `key` Hermes |
| Login selalu "terlalu banyak percobaan" | Rate-limit melihat semua orang sebagai 127.0.0.1 | Tambah `--proxy-headers --forwarded-allow-ips=127.0.0.1` |
| Upload gagal "413" | `client_max_body_size` nginx terlalu kecil | Set `8m` (langkah 7) |
| OCR / chat / scan gagal setelah ±60 dtk | Timeout proxy | `proxy_read_timeout 300s` |
| Strategi selalu "(template)" | Hermes gagal/timeout → fallback | Lihat `journalctl -u leadngrow-bridge`, cek kuota OpenRouter |
| Pemicu waktu tidak jalan | `SCHEDULER=0` atau aturan dimatikan | Tab **PEMICU**, cek `scheduler.running` di `/bridge/health` (login) |
| Semua orang ter-logout | Bridge restart (sesi di memori) | Normal; login ulang |
| `401` dari webhook | Header `X-Webhook-Secret` salah | Salin secret dari tab DATA → endpoint realtime |

---

## 13. Referensi variabel lingkungan

### `bridge/.env`
| Variabel | Default | Keterangan |
|---|---|---|
| `HERMES_URL` | `http://127.0.0.1:8080` | Alamat gateway Hermes |
| `API_SERVER_KEY` | — | Kunci API gateway (wajib di server) |
| `HERMES_PROFILE_CONFIG` | otomatis | Fallback baca kunci dari config Hermes bila `API_SERVER_KEY` kosong |
| `HERMES_ENABLED` | `1` | `0` = semua tahap deterministik (tanpa LLM, OCR, chat, scan) |
| `HERMES_STAGES` | `3` | Tahap yang memakai Hermes (`2,3` = tambah ringkasan Tahap 2) |
| `HERMES_TIMEOUT` | `150` | Detik per run Hermes |
| `STAGE_DELAY` | `2.5` | Jeda antar tahap (agar animasi kurir terlihat) |
| `BRIDGE_DB` | `bridge/data/leadngrow.db` | Lokasi SQLite (mode WAL) |
| `BIG_UPLOAD_MAX_MB` | `1024` | Batas ukuran satu berkas tabel yang diunggah bertahap |
| `SCHEDULER` | `1` | Pemicu waktu + polling API |
| `BOS_ACCESS_CODE` / `STAFF_ACCESS_CODE` | kosong | Keduanya kosong = login mati (hanya untuk dev lokal) |
| `COOKIE_SECURE` | `0` | `1` di balik HTTPS |
| `PUBLISH_MODE` | `mock` | `live` = posting sungguhan untuk kanal yang dikonfigurasi |
| `META_PAGE_ID` / `META_PAGE_TOKEN` | kosong | Publish Facebook Page |

### Frontend (saat build)
| Variabel | Nilai produksi |
|---|---|
| `VITE_OFFICE_MODE` | `bridge` |

### Profil Hermes `~/.hermes/profiles/leadngrow/`
| Berkas | Isi penting |
|---|---|
| `.env` | `OPENROUTER_API_KEY` |
| `config.yaml` | `platforms.api_server.host: 127.0.0.1`, `port: 8080`, `key: <rahasia>`, model |
