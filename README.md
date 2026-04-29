# Telegram Currency Converter Bot

Bot Telegram sederhana seperti Not Slava: membaca nominal + mata uang dari chat, lalu otomatis membalas konversi ke mata uang lain.

## Fitur

- Deteksi otomatis teks seperti `100 USD`, `$10`, `Rp 50.000`, `1.5M IDR`, `1 BTC`, `0.5 ETH`, `100 USDT`
- Bisa dipakai di private chat atau group
- Kurs fiat dari API publik `open.er-api.com`
- Harga crypto dari API publik CoinGecko
- Cache kurs fiat 30 menit dan crypto 5 menit agar ringan untuk VPS
- Command `/start`, `/help`, `/currencies`, `/setcurrencies`
- Tanpa database besar; hanya file config kecil

## Mata uang yang didukung

USD, IDR/Rp, EUR, GBP, JPY, SGD, MYR, CNY/RMB, AUD, CAD, CHF, HKD, THB, PHP, VND, KRW, INR, TRY, RUB, AED.

Crypto: BTC, ETH, BNB, SOL, XRP, DOGE, TON, USDT, USDC, ADA, AVAX, TRX, LTC, BCH, DOT, LINK, SHIB, PEPE, POL/MATIC.

## Cara install di VPS

```bash
mkdir -p /root/currency-converter-bot
cd /root/currency-converter-bot
# upload/copy currency_converter_bot.py dan README.md ke folder ini
chmod +x currency_converter_bot.py
```

## Buat `.env`

```bash
nano /root/currency-converter-bot/.env
```

Isi:

```env
TELEGRAM_BOT_TOKEN=TOKEN_BOTFATHER_KAMU
```

Amankan:

```bash
chmod 600 /root/currency-converter-bot/.env
```

## Tes tanpa Telegram

```bash
python3 currency_converter_bot.py --test "100 USD, Rp 50rb, 1 BTC, 0.5 ETH, 100 USDT"
```

## Jalankan manual

```bash
python3 currency_converter_bot.py
```

## Jalankan pakai screen

```bash
screen -S currency-bot
cd /root/currency-converter-bot
python3 currency_converter_bot.py
```

Lepas screen: `Ctrl+A`, lalu `D`.

Masuk lagi:

```bash
screen -r currency-bot
```

Stop:

```bash
screen -S currency-bot -X quit
```

## Jalankan pakai systemd

Buat service:

```bash
sudo nano /etc/systemd/system/currency-converter-bot.service
```

Isi:

```ini
[Unit]
Description=Telegram Currency Converter Bot
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=/root/currency-converter-bot
EnvironmentFile=/root/currency-converter-bot/.env
ExecStart=/usr/bin/python3 /root/currency-converter-bot/currency_converter_bot.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Aktifkan:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now currency-converter-bot
sudo systemctl status currency-converter-bot
```

Lihat log:

```bash
journalctl -u currency-converter-bot -f
```

Restart:

```bash
sudo systemctl restart currency-converter-bot
```

Stop:

```bash
sudo systemctl stop currency-converter-bot
```

## Command Telegram

```text
/start
/help
/currencies
/setcurrencies IDR USD EUR SGD MYR BTC ETH USDT
```

## Catatan

- Bot ini hanya converter kurs, bukan bot trading/mint.
- Untuk group, pastikan privacy mode BotFather sesuai kebutuhan. Jika privacy mode aktif, bot mungkin hanya membaca command/reply/mention, bukan semua pesan group.
