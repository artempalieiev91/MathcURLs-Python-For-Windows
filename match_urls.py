"""
Match URL pairs from input.csv: HTTP redirects (requests), then browser redirects (Playwright).

Один запуск виконує обидва кроки підряд (HTTP, потім Playwright, якщо є пари для браузера).

  py -3 match_urls.py

Опційно:  py -3 match_urls.py --input my.csv   або   py -3 match_urls.py --limit 50

Перед першим запуском: pip install -r requirements.txt && playwright install chromium
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path
from urllib.parse import urlparse

import requests

INPUT_FILE = "input.csv"
OUTPUT_FILE = "output.csv"
TMP_FILE = "puppeteer_needed.tmp.csv"

USER_AGENT_HTTP = "Mozilla/5.0"
USER_AGENT_BROWSER = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)


def normalize_url(raw_url: str) -> str:
    raw_url = raw_url.strip()
    if not raw_url:
        return ""
    try:
        if not raw_url.startswith(("http://", "https://")):
            raw_url = "https://" + raw_url
        parsed = urlparse(raw_url)
        if not parsed.netloc:
            return ""
        host = parsed.netloc.lower()
        if host.startswith("www."):
            host = host[4:]
        path = (parsed.path or "").rstrip("/").lower()
        return host + path
    except Exception:
        return ""


def ensure_scheme(url: str) -> str:
    url = url.strip()
    if not url.startswith(("http://", "https://")):
        return "https://" + url
    return url


def get_final_curl_url(url: str) -> str:
    """Follow redirects with HEAD; fallback to GET if HEAD fails. Mirrors PHP curl behavior."""
    url = ensure_scheme(url)
    session = requests.Session()
    headers = {"User-Agent": USER_AGENT_HTTP}
    try:
        r = session.head(url, allow_redirects=True, timeout=15, headers=headers)
        if r.status_code == 405:
            r = session.get(url, allow_redirects=True, timeout=15, headers=headers, stream=True)
            r.close()
        return r.url
    except requests.exceptions.Timeout:
        return "TIMEOUT_CURL"
    except requests.exceptions.RequestException:
        return ""
    finally:
        session.close()


def progress_bar(index: int, total: int, width: int = 30) -> str:
    if total <= 0:
        return f"[{'-' * width}] 0% (0/0)"
    percent = (index * 100) // total
    done = (percent * width) // 100
    left = width - done
    return f"[{'#' * done}{'-' * left}] {percent}% ({index}/{total})"


def step1_http(
    *,
    base: Path,
    input_filename: str,
    max_rows: int | None,
) -> None:
    print("=== Step 1: HTTP redirect checking (requests) ===")
    input_path = base / input_filename
    output_path = base / OUTPUT_FILE
    tmp_path = base / TMP_FILE

    if not input_path.is_file():
        print(f"Missing {input_path.name}", file=sys.stderr)
        sys.exit(1)

    with open(input_path, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    rows = [r for r in rows if r and any((c or "").strip() for c in r[:2])]
    if max_rows is not None:
        rows = rows[:max_rows]
        print(f"Обмеження: перші {len(rows)} рядків з {input_filename}")
    total = len(rows)

    with (
        open(output_path, "w", newline="", encoding="utf-8") as out_f,
        open(tmp_path, "w", newline="", encoding="utf-8") as tmp_f,
    ):
        writer = csv.writer(out_f)
        tmp_writer = csv.writer(tmp_f)

        for index, data in enumerate(rows, start=1):
            bar = progress_bar(index, total)
            sys.stdout.write(f"\r{bar}{' ' * 10}")
            sys.stdout.flush()

            if len(data) < 2:
                continue
            source_url = (data[0] or "").strip()
            second_url = (data[1] or "").strip()

            if source_url == second_url:
                writer.writerow([source_url, second_url, "Matched"])
                continue

            final1 = get_final_curl_url(source_url)
            final2 = get_final_curl_url(second_url)

            if final1 == "TIMEOUT_CURL" or final2 == "TIMEOUT_CURL":
                writer.writerow([source_url, second_url, "One of websites is dead"])
                tmp_writer.writerow([source_url, second_url])
                continue
            if not final1 or not final2:
                writer.writerow([source_url, second_url, "One of websites is dead"])
                tmp_writer.writerow([source_url, second_url])
                continue

            if normalize_url(final1) == normalize_url(final2):
                writer.writerow([source_url, second_url, "Matched with redirect"])
            else:
                tmp_writer.writerow([source_url, second_url])

    print("\n")
    print("Step 1 complete.")


def step2_browser(*, base: Path) -> None:
    from playwright.sync_api import sync_playwright

    tmp_path = base / TMP_FILE
    output_path = base / OUTPUT_FILE

    if not tmp_path.is_file() or tmp_path.stat().st_size == 0:
        print("No pairs in puppeteer_needed.tmp.csv — skipping browser step.")
        return

    with open(tmp_path, newline="", encoding="utf-8") as f:
        records = [r for r in csv.reader(f) if len(r) >= 2 and (r[0].strip() or r[1].strip())]

    if not records:
        print("puppeteer_needed.tmp.csv is empty — skipping browser step.")
        return

    print("=== Step 2: Playwright browser redirect checking ===")
    print(f"Checking {len(records)} pair(s)...")

    def get_final_url(page, input_url: str) -> str | None:
        full_url = input_url.strip()
        if not full_url.startswith(("http://", "https://")):
            full_url = "https://" + full_url
        try:
            page.goto(full_url, wait_until="domcontentloaded", timeout=20000)
            return page.url
        except Exception as e:
            print(f"\nWarning: Error opening {input_url}: {e}")
            return None

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            with open(output_path, "a", newline="", encoding="utf-8") as out_f:
                writer = csv.writer(out_f)
                total = len(records)
                for index, row in enumerate(records, start=1):
                    url1, url2 = row[0].strip(), row[1].strip()
                    bar = progress_bar(index, total)
                    sys.stdout.write(f"\r{bar} Checking: {url1}")
                    sys.stdout.flush()

                    page = browser.new_page(user_agent=USER_AGENT_BROWSER)
                    try:
                        final1 = get_final_url(page, url1)
                    finally:
                        page.close()

                    page = browser.new_page(user_agent=USER_AGENT_BROWSER)
                    try:
                        final2 = get_final_url(page, url2)
                    finally:
                        page.close()

                    if not final1 or not final2:
                        print(f"\nOne of websites is dead: {url1}, {url2}")
                        writer.writerow([url1, url2, "One of websites is dead"])
                        continue

                    if normalize_url(final1) == normalize_url(final2):
                        print(f"\nMatch with redirect (Playwright): {url1} -> {final1}")
                        writer.writerow([url1, url2, "Match with redirect with Puppeteer"])
                    else:
                        print(f"\nNo match: {url1} -> {final1} | {url2} -> {final2}")
                        writer.writerow([url1, url2, "No Redirect or not Match"])
        finally:
            browser.close()

    print("\nPlaywright step completed.")
    print(f"Done. Results in {OUTPUT_FILE}")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Порівняння пар URL з CSV (HTTP + Playwright).")
    p.add_argument(
        "--input",
        "-i",
        default=INPUT_FILE,
        metavar="FILE",
        help=f"Вхідний CSV (два стовпчики A,B). За замовчуванням: {INPUT_FILE}",
    )
    p.add_argument(
        "--limit",
        "-n",
        type=int,
        default=None,
        metavar="N",
        help="Обробити лише перші N рядків (швидкий тест на великому файлі).",
    )
    return p.parse_args()


def main() -> None:
    args = parse_args()
    base = Path(__file__).resolve().parent
    step1_http(base=base, input_filename=args.input, max_rows=args.limit)
    step2_browser(base=base)


if __name__ == "__main__":
    main()
