#!/usr/bin/env python3
import argparse
import json
import os
import re
import time
import urllib.parse
import urllib.request
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


DEFAULT_TARGETS = ["IDR", "USD", "EUR", "SGD", "MYR", "BTC", "ETH", "USDT"]
CONFIG_FILE = "config.json"
RATES_FILE = "rates_cache.json"
CRYPTO_RATES_FILE = "crypto_rates_cache.json"
RATES_TTL_SECONDS = 60 * 30
CRYPTO_RATES_TTL_SECONDS = 60 * 5
UPDATE_TIMEOUT = 25

CURRENCY_ALIASES = {
    "$": "USD",
    "US$": "USD",
    "USD": "USD",
    "DOLLAR": "USD",
    "DOLLARS": "USD",
    "RP": "IDR",
    "IDR": "IDR",
    "RUPIAH": "IDR",
    "€": "EUR",
    "EUR": "EUR",
    "EURO": "EUR",
    "£": "GBP",
    "GBP": "GBP",
    "POUND": "GBP",
    "¥": "JPY",
    "JPY": "JPY",
    "YEN": "JPY",
    "SGD": "SGD",
    "S$": "SGD",
    "MYR": "MYR",
    "RM": "MYR",
    "CNY": "CNY",
    "RMB": "CNY",
    "AUD": "AUD",
    "CAD": "CAD",
    "CHF": "CHF",
    "HKD": "HKD",
    "THB": "THB",
    "PHP": "PHP",
    "VND": "VND",
    "KRW": "KRW",
    "INR": "INR",
    "TRY": "TRY",
    "RUB": "RUB",
    "AED": "AED",
    "BTC": "BTC",
    "BITCOIN": "BTC",
    "ETH": "ETH",
    "ETHER": "ETH",
    "ETHEREUM": "ETH",
    "BNB": "BNB",
    "SOL": "SOL",
    "SOLANA": "SOL",
    "XRP": "XRP",
    "DOGE": "DOGE",
    "DOGECOIN": "DOGE",
    "TON": "TON",
    "USDT": "USDT",
    "USDC": "USDC",
    "ADA": "ADA",
    "AVAX": "AVAX",
    "TRX": "TRX",
    "LTC": "LTC",
    "BCH": "BCH",
    "DOT": "DOT",
    "LINK": "LINK",
    "SHIB": "SHIB",
    "PEPE": "PEPE",
    "POL": "POL",
    "MATIC": "POL",
}

SUPPORTED_CURRENCIES = sorted(set(CURRENCY_ALIASES.values()))
CURRENCY_PATTERN = "|".join(re.escape(key) for key in sorted(CURRENCY_ALIASES, key=len, reverse=True))

CRYPTO_IDS = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "BNB": "binancecoin",
    "SOL": "solana",
    "XRP": "ripple",
    "DOGE": "dogecoin",
    "TON": "the-open-network",
    "USDT": "tether",
    "USDC": "usd-coin",
    "ADA": "cardano",
    "AVAX": "avalanche-2",
    "TRX": "tron",
    "LTC": "litecoin",
    "BCH": "bitcoin-cash",
    "DOT": "polkadot",
    "LINK": "chainlink",
    "SHIB": "shiba-inu",
    "PEPE": "pepe",
    "POL": "polygon-ecosystem-token",
}
CRYPTO_CURRENCIES = set(CRYPTO_IDS)

PREFIX_PATTERN = re.compile(
    r"(?i)(?<![A-Z0-9])"
    r"(?P<currency>" + CURRENCY_PATTERN + r")"
    r"\s*(?P<amount>[0-9][0-9.,]*(?:\s?(?:K|M|B|RB|RIBU|JT|JUTA))?)"
)

SUFFIX_PATTERN = re.compile(
    r"(?i)(?<![A-Z0-9])"
    r"(?P<amount>[0-9][0-9.,]*(?:\s?(?:K|M|B|RB|RIBU|JT|JUTA))?)\s*"
    r"(?P<currency>" + CURRENCY_PATTERN + r")"
    r"(?![A-Z0-9])"
)


def load_env_file(path=".env"):
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def normalize_currency(raw):
    value = raw.upper().strip()
    return CURRENCY_ALIASES.get(value)


def parse_amount(raw):
    text = raw.upper().strip().replace(" ", "")
    while text and text[-1] in ".,":
        text = text[:-1]
    multiplier = Decimal("1")
    if text.endswith("RIBU"):
        multiplier = Decimal("1000")
        text = text[:-4]
    elif text.endswith("JUTA"):
        multiplier = Decimal("1000000")
        text = text[:-4]
    elif text.endswith("RB"):
        multiplier = Decimal("1000")
        text = text[:-2]
    elif text.endswith("JT"):
        multiplier = Decimal("1000000")
        text = text[:-2]
    elif text.endswith("K"):
        multiplier = Decimal("1000")
        text = text[:-1]
    elif text.endswith("M"):
        multiplier = Decimal("1000000")
        text = text[:-1]
    elif text.endswith("B"):
        multiplier = Decimal("1000000000")
        text = text[:-1]

    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        parts = text.split(",")
        if len(parts[-1]) == 3 and len(parts) > 1:
            text = "".join(parts)
        else:
            text = text.replace(",", ".")
    elif "." in text:
        parts = text.split(".")
        if len(parts[-1]) == 3 and len(parts) > 1:
            text = "".join(parts)

    try:
        return Decimal(text) * multiplier
    except InvalidOperation:
        return None


def find_amounts(text):
    candidates = []
    seen = set()
    for pattern in (PREFIX_PATTERN, SUFFIX_PATTERN):
        for match in pattern.finditer(text):
            currency = normalize_currency(match.group("currency"))
            amount = parse_amount(match.group("amount"))
            if not currency or amount is None:
                continue
            key = (match.start(), match.end(), currency, str(amount))
            if key in seen:
                continue
            seen.add(key)
            candidates.append(
                {
                    "amount": amount,
                    "currency": currency,
                    "text": match.group(0).strip(),
                    "start": match.start(),
                    "end": match.end(),
                }
            )

    results = []
    occupied_until = -1
    for item in sorted(candidates, key=lambda candidate: (candidate["start"], candidate["end"])):
        if item["start"] < occupied_until:
            continue
        results.append(item)
        occupied_until = item["end"]
    return results


def read_json(path, fallback):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (FileNotFoundError, json.JSONDecodeError):
        return fallback


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, sort_keys=True)


def load_config():
    config = read_json(CONFIG_FILE, {})
    config.setdefault("targets", DEFAULT_TARGETS)
    return config


def save_config(config):
    write_json(CONFIG_FILE, config)


def fetch_json(url, timeout=30):
    request = urllib.request.Request(url, headers={"User-Agent": "currency-converter-telegram-bot/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def load_rates():
    cached = read_json(RATES_FILE, {})
    now = int(time.time())
    if cached.get("rates") and now - int(cached.get("timestamp", 0)) < RATES_TTL_SECONDS:
        return ensure_decimal_rates(cached["rates"])

    data = fetch_json("https://open.er-api.com/v6/latest/USD")
    if data.get("result") != "success" or not data.get("rates"):
        if cached.get("rates"):
            return ensure_decimal_rates(cached["rates"])
        raise RuntimeError("Gagal mengambil kurs dari API")

    rates = {key.upper(): Decimal(str(value)) for key, value in data["rates"].items()}
    serializable = {key: str(value) for key, value in rates.items()}
    write_json(RATES_FILE, {"timestamp": now, "rates": serializable})
    return rates


def load_crypto_rates():
    cached = read_json(CRYPTO_RATES_FILE, {})
    now = int(time.time())
    if cached.get("rates") and now - int(cached.get("timestamp", 0)) < CRYPTO_RATES_TTL_SECONDS:
        return ensure_decimal_rates(cached["rates"])

    ids = ",".join(CRYPTO_IDS.values())
    url = "https://api.coingecko.com/api/v3/simple/price?ids=" + urllib.parse.quote(ids) + "&vs_currencies=usd"
    data = fetch_json(url)
    rates = {}
    for symbol, coin_id in CRYPTO_IDS.items():
        usd_price = data.get(coin_id, {}).get("usd")
        if usd_price is not None:
            rates[symbol] = Decimal(str(usd_price))

    if not rates:
        if cached.get("rates"):
            return ensure_decimal_rates(cached["rates"])
        raise RuntimeError("Gagal mengambil harga crypto dari API")

    serializable = {key: str(value) for key, value in rates.items()}
    write_json(CRYPTO_RATES_FILE, {"timestamp": now, "rates": serializable})
    return rates


def ensure_decimal_rates(rates):
    return {key: value if isinstance(value, Decimal) else Decimal(str(value)) for key, value in rates.items()}


def load_all_rates():
    fiat_rates = load_rates()
    crypto_rates = load_crypto_rates()
    return fiat_rates, crypto_rates


def currency_to_usd(amount, currency, fiat_rates, crypto_rates):
    if currency in CRYPTO_CURRENCIES:
        if currency not in crypto_rates:
            raise ValueError(f"Crypto tidak didukung: {currency}")
        return amount * crypto_rates[currency]
    if currency not in fiat_rates:
        raise ValueError(f"Mata uang tidak didukung: {currency}")
    return amount / fiat_rates[currency]


def usd_to_currency(usd_value, currency, fiat_rates, crypto_rates):
    if currency in CRYPTO_CURRENCIES:
        if currency not in crypto_rates:
            raise ValueError(f"Crypto tidak didukung: {currency}")
        return usd_value / crypto_rates[currency]
    if currency not in fiat_rates:
        raise ValueError(f"Mata uang tidak didukung: {currency}")
    return usd_value * fiat_rates[currency]


def convert(amount, source, target, fiat_rates, crypto_rates):
    usd_value = currency_to_usd(amount, source, fiat_rates, crypto_rates)
    return usd_to_currency(usd_value, target, fiat_rates, crypto_rates)


def format_decimal(value, currency):
    if currency in CRYPTO_CURRENCIES:
        if value >= Decimal("1"):
            quantized = value.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
            text = f"{quantized:,.6f}".rstrip("0").rstrip(".")
            return f"{text} {currency}"
        quantized = value.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)
        text = f"{quantized:,.8f}".rstrip("0").rstrip(".")
        return f"{text} {currency}"
    if currency in {"IDR", "JPY", "KRW", "VND"}:
        quantized = value.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        return f"{quantized:,.0f} {currency}"
    if value >= Decimal("1000"):
        quantized = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return f"{quantized:,.2f} {currency}"
    quantized = value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    text = f"{quantized:,.4f}".rstrip("0").rstrip(".")
    return f"{text} {currency}"


def build_conversion_reply(text, targets):
    matches = find_amounts(text)
    if not matches:
        return None

    fiat_rates, crypto_rates = load_all_rates()
    chunks = []
    for item in matches[:5]:
        amount = item["amount"]
        source = item["currency"]
        output_targets = [target for target in targets if target != source]
        if not output_targets:
            output_targets = [target for target in DEFAULT_TARGETS if target != source]

        lines = [f"{format_decimal(amount, source)} ≈"]
        for target in output_targets[:8]:
            value = convert(amount, source, target, fiat_rates, crypto_rates)
            lines.append(f"• {format_decimal(value, target)}")
        chunks.append("\n".join(lines))

    return "\n\n".join(chunks)


def telegram_api(token, method, payload=None, timeout=60):
    payload = payload or {}
    url = f"https://api.telegram.org/bot{token}/{method}"
    data = urllib.parse.urlencode(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        result = json.loads(response.read().decode("utf-8"))
    if not result.get("ok"):
        raise RuntimeError(f"Telegram API error: {result}")
    return result["result"]


def send_message(token, chat_id, text, reply_to_message_id=None):
    payload = {
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": "true",
    }
    if reply_to_message_id:
        payload["reply_to_message_id"] = reply_to_message_id
    return telegram_api(token, "sendMessage", payload)


def handle_command(token, message, config):
    chat_id = message["chat"]["id"]
    text = (message.get("text") or "").strip()
    parts = text.split()
    command = parts[0].split("@", 1)[0].lower()

    if command == "/start":
        send_message(
            token,
            chat_id,
            "Halo. Kirim nominal + mata uang, nanti saya convert otomatis.\n\n"
            "Contoh:\n"
            "100 USD\n"
            "$10\n"
            "Rp 50.000\n"
            "25 SGD\n"
            "1 BTC\n"
            "0.5 ETH\n"
            "100 USDT\n\n"
            "Command:\n"
            "/help - bantuan\n"
            "/currencies - lihat output default\n"
            "/setcurrencies IDR USD EUR SGD MYR BTC ETH USDT - ubah output default",
        )
        return

    if command == "/help":
        send_message(
            token,
            chat_id,
            "Fiat: USD, IDR/Rp, EUR, GBP, JPY, SGD, MYR, CNY, AUD, CAD, CHF, HKD, THB, PHP, VND, KRW, INR.\n"
            "Crypto: BTC, ETH, BNB, SOL, XRP, DOGE, TON, USDT, USDC, ADA, AVAX, TRX, LTC, DOT, LINK, SHIB, PEPE.\n"
            "Bisa juga pakai simbol: $, Rp, €, £, ¥.\n"
            "Contoh: `100 USD`, `$10`, `Rp 50.000`, `1.5M IDR`, `1 BTC`, `0.5 ETH`, `100 USDT`.",
        )
        return

    if command == "/currencies":
        send_message(token, chat_id, "Output default: " + ", ".join(config.get("targets", DEFAULT_TARGETS)))
        return

    if command == "/setcurrencies":
        targets = []
        for raw in parts[1:]:
            currency = normalize_currency(raw)
            if currency and currency in SUPPORTED_CURRENCIES and currency not in targets:
                targets.append(currency)
        if not targets:
            send_message(token, chat_id, "Contoh: /setcurrencies IDR USD EUR SGD MYR BTC ETH USDT")
            return
        config["targets"] = targets
        save_config(config)
        send_message(token, chat_id, "Output default diubah: " + ", ".join(targets))
        return


def handle_message(token, message, config):
    text = message.get("text") or ""
    if not text:
        return
    if text.startswith("/"):
        handle_command(token, message, config)
        return

    reply = build_conversion_reply(text, config.get("targets", DEFAULT_TARGETS))
    if reply:
        send_message(token, message["chat"]["id"], reply, message.get("message_id"))


def run_bot(token):
    config = load_config()
    offset = None
    while True:
        try:
            payload = {"timeout": UPDATE_TIMEOUT}
            if offset is not None:
                payload["offset"] = offset
            updates = telegram_api(token, "getUpdates", payload, timeout=UPDATE_TIMEOUT + 10)
            for update in updates:
                offset = update["update_id"] + 1
                message = update.get("message") or update.get("edited_message")
                if message:
                    handle_message(token, message, config)
                    config = load_config()
        except KeyboardInterrupt:
            raise
        except Exception as exc:
            print(f"Error: {exc}", flush=True)
            time.sleep(5)


def run_test(text):
    matches = find_amounts(text)
    print("Matches:")
    for item in matches:
        print(f"- {item['text']} => {item['amount']} {item['currency']}")
    reply = build_conversion_reply(text, DEFAULT_TARGETS)
    print("\nReply:")
    print(reply or "(tidak ada nominal terdeteksi)")


def main():
    parser = argparse.ArgumentParser(description="Telegram currency converter bot")
    parser.add_argument("--test", help="Tes parsing dan konversi tanpa Telegram")
    args = parser.parse_args()

    load_env_file()
    if args.test:
        run_test(args.test)
        return

    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise SystemExit("TELEGRAM_BOT_TOKEN belum diisi")
    run_bot(token)


if __name__ == "__main__":
    main()
