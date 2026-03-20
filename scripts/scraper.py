import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, date
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup


BASE_URL = "https://www.investing.com/economic-calendar/"

COUNTRY_MAP = {
    'united states': 'USD', 'us': 'USD',
    'euro zone': 'EUR', 'eurozone': 'EUR', 'germany': 'EUR', 'france': 'EUR',
    'united kingdom': 'GBP', 'uk': 'GBP',
    'japan': 'JPY', 'jp': 'JPY',
    'australia': 'AUD', 'au': 'AUD',
    'canada': 'CAD', 'ca': 'CAD',
    'switzerland': 'CHF', 'ch': 'CHF',
    'new zealand': 'NZD', 'nz': 'NZD',
    'china': 'CNY', 'cn': 'CNY',
}


def clean_value(text):
    if not text:
        return ''
    text = str(text)
    text = text.replace('&nbsp;', '').replace('&#160;', '')
    text = text.replace('\xa0', '').replace('\u00a0', '')
    text = text.replace('&amp;', '&')
    return text.strip()


MONTH_MAP = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}


DATE_HEADER_RE = re.compile(
    r"^(?P<dow>[A-Za-z]+),\s+(?P<mon>[A-Za-z]+)\s+(?P<day>\d{1,2}),\s+(?P<year>\d{4})$",
    re.IGNORECASE,
)


def normalize_country_key(country_name: str) -> str:
    t = clean_value(country_name).lower()
    t = re.sub(r"[^a-z\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def parse_date_header(text: str) -> Optional[date]:
    t = clean_value(text)
    m = DATE_HEADER_RE.match(t)
    if not m:
        return None
    mon = MONTH_MAP.get(m.group("mon").lower())
    if not mon:
        return None
    return date(int(m.group("year")), mon, int(m.group("day")))


@dataclass(frozen=True)
class CalendarEvent:
    date_utc: str
    currency: str
    country: str
    event: str
    actual: str
    forecast: str
    previous: str
    source_url: str

    def to_dict(self) -> Dict[str, str]:
        return {
            "date_utc": self.date_utc,
            "currency": self.currency,
            "country": self.country,
            "event": self.event,
            "actual": self.actual,
            "forecast": self.forecast,
            "previous": self.previous,
            "source_url": self.source_url,
        }


def _extract_country(tr: "BeautifulSoup") -> Tuple[str, str]:
    flag_span = tr.select_one("span[role='img'][aria-label]")
    country_name = clean_value(flag_span.get("aria-label", "")) if flag_span else ""
    currency = COUNTRY_MAP.get(normalize_country_key(country_name), "")
    return country_name, currency


def _extract_event_name_and_url(tr) -> Tuple[str, str]:
    a = tr.select_one("a[href*='/economic-calendar/']")
    if a and a.get("href"):
        event_name = clean_value(a.get_text(" ", strip=True))
        href = clean_value(a.get("href"))
        full_url = href if href.startswith("http") else urljoin(BASE_URL, href)
        return event_name, full_url

    # Fallback: sometimes holiday rows have no link; try to pick a "best" text.
    candidates: List[str] = []
    for el in tr.select("div, span"):
        t = clean_value(el.get_text(" ", strip=True))
        if not t:
            continue
        if t.lower() in {"act:", "cons:", "prev."}:
            continue
        if t.lower() in {"holiday"}:
            continue
        # Ignore currency codes like "DE", "JP", "CN"
        if len(t) <= 3 and t.isupper():
            continue
        if "act:" in t.lower() or "cons:" in t.lower() or "prev" in t.lower():
            continue
        candidates.append(t)

    # Prefer the longest candidate (usually the event title).
    candidates = sorted(candidates, key=lambda x: len(x), reverse=True)
    event_name = candidates[0] if candidates else ""
    return event_name, ""


def _extract_impact_values(tr) -> Tuple[str, str, str]:
    # Desktop layout usually uses 3 "align-end" columns.
    tds = tr.select("td.datatable-v2_cell--align-end__BtDxO")
    values: List[str] = []
    for td in tds:
        values.append(clean_value(td.get_text(" ", strip=True)))

    actual = values[0] if len(values) >= 1 else ""
    forecast = values[1] if len(values) >= 2 else ""
    previous = values[2] if len(values) >= 3 else ""
    return actual, forecast, previous


def extract_events_from_html(html: str) -> List[CalendarEvent]:
    soup = BeautifulSoup(html, "lxml")
    events: List[CalendarEvent] = []

    current_date: Optional[date] = None

    # Iterate row-by-row to keep the date context.
    for tr in soup.select("tr[id], tr"):
        if not hasattr(tr, "get_text"):
            continue

        # Detect day header rows (e.g. "Friday, March 20, 2026")
        row_text = clean_value(tr.get_text(" ", strip=True))
        maybe_day = parse_date_header(row_text)
        if maybe_day:
            current_date = maybe_day
            continue

        if current_date is None:
            continue

        # Detect whether this row contains an event (link) or holiday label.
        has_event_link = tr.select_one("a[href*='/economic-calendar/']") is not None
        has_holiday_label = "Holiday" in row_text
        if not (has_event_link or has_holiday_label):
            continue

        country_name, currency = _extract_country(tr)
        if not country_name:
            continue
        event_name, source_url = _extract_event_name_and_url(tr)
        if not event_name:
            continue

        actual, forecast, previous = _extract_impact_values(tr)

        events.append(
            CalendarEvent(
                date_utc=current_date.isoformat(),
                currency=currency,
                country=country_name,
                event=event_name,
                actual=actual,
                forecast=forecast,
                previous=previous,
                source_url=source_url,
            )
        )

    return events


def update_status(status_path: Path, payload: Dict[str, object]) -> None:
    status_path.parent.mkdir(parents=True, exist_ok=True)
    with status_path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def write_calendar(calendar_path: Path, events: List[CalendarEvent], updated_utc: str) -> None:
    calendar_path.parent.mkdir(parents=True, exist_ok=True)
    with_actual = sum(1 for e in events if e.actual and e.actual not in {"-", "—"})
    data = {
        "meta": {
            "source": "InvestingCom",
            "updated_utc": updated_utc,
            "count": len(events),
            "with_actual": with_actual,
        },
        "events": [e.to_dict() for e in events],
    }
    with calendar_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def fetch_calendar_for_url(session: requests.Session, url: str, timeout_sec: int = 30) -> str:
    resp = session.get(url, timeout=timeout_sec, allow_redirects=True)
    resp.raise_for_status()
    return resp.text


def fetch_html_for_range(
    session: requests.Session,
    start_date: date,
    end_date: date,
    retry_sleep_sec: int = 60,
) -> Optional[str]:
    # Try range params first to reduce requests.
    url_candidates = [
        f"{BASE_URL}?from={start_date.isoformat()}&to={end_date.isoformat()}",
        f"{BASE_URL}?fromDate={start_date.isoformat()}&toDate={end_date.isoformat()}",
        f"{BASE_URL}?start={start_date.isoformat()}&end={end_date.isoformat()}",
    ]

    for url in url_candidates:
        for attempt in range(3):
            try:
                html = fetch_calendar_for_url(session, url)
                # Basic validation: ensure at least one relevant date header is present.
                for d in (start_date, end_date):
                    if d.strftime("%B") and d.isoformat() in html:
                        return html
                    if d.isoformat() in html:
                        return html
                return html
            except requests.HTTPError as e:
                status_code = getattr(e.response, "status_code", None)
                if status_code == 429:
                    time.sleep(retry_sleep_sec)
                    continue
                break
            except Exception:
                break

    return None


def fetch_html_for_single_date(
    session: requests.Session,
    target_date: date,
    retry_sleep_sec: int = 60,
) -> Optional[str]:
    date_str = target_date.isoformat()
    url_candidates = [
        f"{BASE_URL}?day={date_str}",
        f"{BASE_URL}?date={date_str}",
        f"{BASE_URL}?calendar_date={date_str}",
        BASE_URL,
    ]

    for url in url_candidates:
        for attempt in range(3):
            try:
                html = fetch_calendar_for_url(session, url)
                return html
            except requests.HTTPError as e:
                status_code = getattr(e.response, "status_code", None)
                if status_code == 429:
                    time.sleep(retry_sleep_sec)
                    continue
                break
            except Exception:
                break
    return None


def main() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    scripts_dir = repo_root / "scripts"
    data_dir = repo_root / "data"
    calendar_path = data_dir / "calendar.json"
    status_path = data_dir / "status.json"

    start_date = datetime.utcnow().date() - timedelta(days=7)
    end_date = datetime.utcnow().date() + timedelta(days=14)

    update_status(
        status_path,
        {
            "status": "scraping",
            "last_update": datetime.utcnow().isoformat(),
            "events_total": 0,
        },
    )

    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": "Mozilla/5.0",
            "Accept-Language": "en-US,en;q=0.9",
        }
    )

    events_by_key: Dict[str, CalendarEvent] = {}

    updated_utc = datetime.utcnow().isoformat()

    html_range = fetch_html_for_range(session, start_date, end_date)
    dates_seen = []
    if html_range:
        events = extract_events_from_html(html_range)
        for e in events:
            key = f"{e.date_utc}|{e.event}|{e.source_url}"
            events_by_key[key] = e
        dates_seen = sorted({e.date_utc for e in events_by_key.values()})

    # If range params did not yield the required variety, fetch per day.
    if len(events_by_key) == 0 or len(dates_seen) < 3:
        for i in range((end_date - start_date).days + 1):
            d = start_date + timedelta(days=i)
            html_day = fetch_html_for_single_date(session, d)
            if not html_day:
                continue
            events = extract_events_from_html(html_day)
            for e in events:
                key = f"{e.date_utc}|{e.event}|{e.source_url}"
                events_by_key[key] = e

            # Small delay to reduce 429 probability.
            time.sleep(2)

    all_events = sorted(events_by_key.values(), key=lambda x: (x.date_utc, x.event))
    update_payload = {
        "status": "success" if all_events else "success_no_events",
        "last_update": updated_utc,
        "events_total": len(all_events),
    }
    update_status(status_path, update_payload)
    write_calendar(calendar_path, all_events, updated_utc)


if __name__ == "__main__":
    main()

