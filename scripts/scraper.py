#!/usr/bin/env python3
"""
Economic Calendar Scraper for Investing.com
Version 2.0 - With timeout, error handling, and debug output
"""

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    import requests
    from bs4 import BeautifulSoup
except ImportError as e:
    print(f"ERROR: Missing dependency: {e}")
    sys.exit(1)

# Configuration
DAYS_BACK = 7
DAYS_AHEAD = 14
DATA_DIR = Path(__file__).parent.parent / 'data'
OUTPUT_FILE = DATA_DIR / 'calendar.json'
STATUS_FILE = DATA_DIR / 'status.json'

# Timeout in seconds
TIMEOUT = 30

# Headers to look like a real browser
HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.9',
    'Accept-Encoding': 'gzip, deflate, br',
    'Cache-Control': 'no-cache',
    'Pragma': 'no-cache',
    'Sec-Ch-Ua': '"Chromium";v="122", "Not(A:Brand";v="24", "Google Chrome";v="122"',
    'Sec-Ch-Ua-Mobile': '?0',
    'Sec-Ch-Ua-Platform': '"Windows"',
    'Sec-Fetch-Dest': 'document',
    'Sec-Fetch-Mode': 'navigate',
    'Sec-Fetch-Site': 'none',
    'Sec-Fetch-User': '?1',
    'Upgrade-Insecure-Requests': '1',
}

# Country code mapping
COUNTRY_MAP = {
    'united states': 'USD', 'us': 'USD', 'usa': 'USD', 'usd': 'USD', 'u.s.': 'USD',
    'euro zone': 'EUR', 'eurozone': 'EUR', 'eu': 'EUR', 'eur': 'EUR', 'emu': 'EUR',
    'germany': 'EUR', 'german': 'EUR', 'france': 'EUR', 'french': 'EUR',
    'italy': 'EUR', 'italian': 'EUR', 'spain': 'EUR', 'spanish': 'EUR',
    'netherlands': 'EUR', 'belgium': 'EUR', 'austria': 'EUR', 'portugal': 'EUR',
    'greece': 'EUR', 'ireland': 'EUR', 'finland': 'EUR',
    'united kingdom': 'GBP', 'uk': 'GBP', 'gbp': 'GBP', 'britain': 'GBP', 'british': 'GBP',
    'japan': 'JPY', 'jp': 'JPY', 'jpy': 'JPY', 'japanese': 'JPY',
    'australia': 'AUD', 'au': 'AUD', 'aud': 'AUD', 'australian': 'AUD',
    'canada': 'CAD', 'ca': 'CAD', 'cad': 'CAD', 'canadian': 'CAD',
    'switzerland': 'CHF', 'ch': 'CHF', 'chf': 'CHF', 'swiss': 'CHF',
    'new zealand': 'NZD', 'nz': 'NZD', 'nzd': 'NZD',
    'china': 'CNY', 'cn': 'CNY', 'cny': 'CNY', 'cnh': 'CNY', 'chinese': 'CNY',
}


def log(msg):
    """Print with timestamp."""
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}")


def clean_text(text):
    """Remove HTML entities and normalize whitespace."""
    if not text:
        return ''
    text = str(text)
    # Remove HTML entities
    text = text.replace('&nbsp;', ' ').replace('&#160;', ' ')
    text = text.replace('\xa0', ' ').replace('\u00a0', ' ')
    text = text.replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')
    text = text.replace('&quot;', '"').replace('&#39;', "'")
    # Normalize whitespace
    text = re.sub(r'\s+', ' ', text)
    return text.strip()


def clean_country(country):
    """Normalize country to currency code."""
    if not country:
        return ''
    country = clean_text(country).lower()
    # Remove common suffixes
    country = re.sub(r'\s*(zone|area)$', '', country)
    # Map to currency code
    mapped = COUNTRY_MAP.get(country)
    if mapped:
        return mapped
    # Try first 3 chars uppercase
    code = re.sub(r'[^a-z]', '', country)[:3].upper()
    return code if len(code) == 3 else ''


def fetch_with_retry(url, max_retries=2):
    """Fetch URL with retries and timeout."""
    for attempt in range(max_retries + 1):
        try:
            log(f"Fetching {url} (attempt {attempt + 1})")
            response = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
            log(f"Response: {response.status_code}, {len(response.text)} bytes")
            
            if response.status_code == 200:
                return response.text
            elif response.status_code == 403:
                log("ERROR: 403 Forbidden - Investing.com blocked us")
                return None
            elif response.status_code == 503:
                log("ERROR: 503 Service Unavailable - Try again later")
                return None
            else:
                log(f"ERROR: HTTP {response.status_code}")
                
        except requests.exceptions.Timeout:
            log(f"ERROR: Timeout after {TIMEOUT}s")
        except requests.exceptions.ConnectionError as e:
            log(f"ERROR: Connection failed: {e}")
        except Exception as e:
            log(f"ERROR: {type(e).__name__}: {e}")
    
    return None


def parse_investing_html(html):
    """Parse Investing.com economic calendar HTML."""
    log("Parsing HTML...")
    soup = BeautifulSoup(html, 'lxml')
    events = []
    
    # Find calendar table
    table = soup.find('table', {'id': 'economicCalendarData'})
    if not table:
        # Try alternative selectors
        table = soup.find('table', class_='genTbl')
        if not table:
            log("WARNING: Could not find calendar table")
            log(f"Page title: {soup.title.string if soup.title else 'No title'}")
            # Save HTML for debugging
            debug_file = DATA_DIR / 'debug_page.html'
            with open(debug_file, 'w', encoding='utf-8') as f:
                f.write(html[:50000])  # First 50KB
            log(f"Saved debug HTML to {debug_file}")
            return events
    
    log("Found calendar table")
    current_date = None
    row_count = 0
    
    for row in table.find_all('tr'):
        row_count += 1
        
        # Check for date header
        date_cell = row.find('td', class_='theDay')
        if date_cell:
            date_text = clean_text(date_cell.get_text())
            try:
                # Format: "Thursday, March 20, 2026"
                current_date = datetime.strptime(date_text, '%A, %B %d, %Y').date()
                log(f"Found date: {current_date}")
            except ValueError:
                try:
                    # Try: "March 20, 2026"
                    current_date = datetime.strptime(date_text, '%B %d, %Y').date()
                except ValueError:
                    pass
            continue
        
        # Check for event row
        event_id = row.get('event_attr_id') or row.get('id', '')
        row_classes = row.get('class', [])
        
        if not event_id and 'js-event-item' not in row_classes:
            continue
        
        try:
            # Time
            time_cell = row.find('td', class_='time')
            time_text = clean_text(time_cell.get_text()) if time_cell else ''
            
            # Country
            flag_cell = row.find('td', class_='flagCur')
            country = ''
            if flag_cell:
                flag_span = flag_cell.find('span')
                if flag_span:
                    country = flag_span.get('title', '') or flag_span.get_text()
                else:
                    country = flag_cell.get_text()
            country = clean_country(country)
            
            if not country:
                continue
            
            # Impact
            impact = 'Low'
            sentiment_cell = row.find('td', class_='sentiment')
            if sentiment_cell:
                bulls = sentiment_cell.find_all('i', class_='grayFullBullishIcon')
                orange_bulls = sentiment_cell.find_all('i', class_='orangeFont')
                all_bulls = len(bulls) + len(orange_bulls)
                if all_bulls >= 3:
                    impact = 'High'
                elif all_bulls >= 2:
                    impact = 'Medium'
            
            # Event title
            event_cell = row.find('td', class_='event')
            title = clean_text(event_cell.get_text()) if event_cell else ''
            if not title:
                continue
            
            # Values
            actual = clean_text(row.find('td', class_='act').get_text()) if row.find('td', class_='act') else ''
            forecast = clean_text(row.find('td', class_='fore').get_text()) if row.find('td', class_='fore') else ''
            previous = clean_text(row.find('td', class_='prev').get_text()) if row.find('td', class_='prev') else ''
            
            # Build datetime
            if not current_date:
                current_date = datetime.now(timezone.utc).date()
            
            hour, minute = 0, 0
            if time_text and ':' in time_text:
                try:
                    time_clean = re.sub(r'[^0-9:]', '', time_text)
                    parts = time_clean.split(':')
                    hour = int(parts[0]) % 24
                    minute = int(parts[1]) if len(parts) > 1 else 0
                except (ValueError, IndexError):
                    pass
            
            event_dt = datetime.combine(
                current_date,
                datetime.min.time().replace(hour=hour, minute=minute),
                tzinfo=timezone.utc
            )
            
            # Source ID
            source_id = str(event_id) if event_id else f"{country}_{event_dt.isoformat()}_{hash(title) % 10000}"
            
            events.append({
                'source_id': source_id,
                'title': title,
                'country': country,
                'date': event_dt.isoformat(),
                'impact': impact,
                'forecast': forecast,
                'previous': previous,
                'actual': actual,
            })
            
        except Exception as e:
            log(f"Error parsing row: {e}")
            continue
    
    log(f"Parsed {row_count} rows, found {len(events)} events")
    return events


def fetch_investing():
    """Fetch from Investing.com."""
    url = 'https://www.investing.com/economic-calendar/'
    html = fetch_with_retry(url)
    
    if not html:
        log("Failed to fetch from Investing.com")
        return []
    
    if '<table' not in html.lower():
        log("WARNING: Response doesn't contain tables - might be blocked")
        return []
    
    return parse_investing_html(html)


def fetch_alternative():
    """Fetch from alternative source (ForexFactory or similar)."""
    log("Trying alternative source...")
    
    # Try ForexFactory
    url = 'https://www.forexfactory.com/calendar'
    html = fetch_with_retry(url)
    
    if html and '<table' in html.lower():
        log("Got ForexFactory HTML, parsing...")
        # ForexFactory parsing would go here
        # For now, return empty
    
    return []


def load_existing():
    """Load existing calendar data."""
    if OUTPUT_FILE.exists():
        try:
            with open(OUTPUT_FILE) as f:
                data = json.load(f)
                return data.get('events', [])
        except (json.JSONDecodeError, IOError) as e:
            log(f"Error loading existing data: {e}")
    return []


def merge_events(existing, new_events):
    """Merge new events with existing, preserving actuals."""
    existing_map = {e['source_id']: e for e in existing}
    
    for event in new_events:
        sid = event['source_id']
        if sid in existing_map:
            # Preserve actual if new is empty
            if not event.get('actual') and existing_map[sid].get('actual'):
                event['actual'] = existing_map[sid]['actual']
        existing_map[sid] = event
    
    events = list(existing_map.values())
    events.sort(key=lambda e: e['date'])
    return events


def save_data(events):
    """Save calendar data."""
    now = datetime.now(timezone.utc)
    
    # Ensure directory exists
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    
    with_actual = sum(1 for e in events if e.get('actual'))
    
    # Main calendar
    calendar_data = {
        'meta': {
            'source': 'InvestingCom',
            'updated_utc': now.isoformat(),
            'count': len(events),
            'with_actual': with_actual,
        },
        'events': events
    }
    
    with open(OUTPUT_FILE, 'w') as f:
        json.dump(calendar_data, f, indent=2)
    
    # Status
    pending = sum(1 for e in events if not e.get('actual') and e['date'] < now.isoformat())
    status = {
        'status': 'ok' if events else 'no_data',
        'last_update': now.isoformat(),
        'events_total': len(events),
        'events_with_actual': with_actual,
        'events_pending': pending,
    }
    
    with open(STATUS_FILE, 'w') as f:
        json.dump(status, f, indent=2)
    
    log(f"Saved {len(events)} events ({with_actual} with actuals)")


def main():
    """Main entry point."""
    log("=" * 50)
    log("Economic Calendar Scraper v2.0")
    log("=" * 50)
    
    # Try Investing.com first
    events = fetch_investing()
    
    # If no events, try alternative
    if not events:
        log("No events from Investing.com, trying alternative...")
        events = fetch_alternative()
    
    # If still no events, keep existing data
    if not events:
        log("No new events found")
        existing = load_existing()
        if existing:
            log(f"Keeping {len(existing)} existing events")
            # Update status to show we tried
            STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(STATUS_FILE, 'w') as f:
                json.dump({
                    'status': 'fetch_failed',
                    'last_attempt': datetime.now(timezone.utc).isoformat(),
                    'events_total': len(existing),
                    'error': 'Could not fetch new data'
                }, f, indent=2)
        return
    
    log(f"Fetched {len(events)} new events")
    
    # Merge with existing
    existing = load_existing()
    merged = merge_events(existing, events)
    
    # Save
    save_data(merged)
    
    log("Done!")
    log("=" * 50)


if __name__ == '__main__':
    main()
