# eco-calendar-investing

## Overview
This repository scrapes the Investing.com **Economic Calendar** on a schedule and stores normalized data as JSON:

- `data/calendar.json` (scraped events)
- `data/status.json` (scrape status + counters)

The repository also includes a simple status page: `index.html`.

## Data API (JSON)
Use the raw GitHub URLs for direct access to the JSON files.

Replace:
- `<OWNER>` with your GitHub username/org
- `<REPO>` with `eco-calendar-investing`
- `<BRANCH>` with your default branch (usually `main`)

Raw URL examples:

- `calendar.json`: `https://raw.githubusercontent.com/<OWNER>/<REPO>/<BRANCH>/data/calendar.json`
- `status.json`: `https://raw.githubusercontent.com/<OWNER>/<REPO>/<BRANCH>/data/status.json`

jsDelivr alternatives:

- `calendar.json`: `https://cdn.jsdelivr.net/gh/<OWNER>/<REPO>@<BRANCH>/data/calendar.json`
- `status.json`: `https://cdn.jsdelivr.net/gh/<OWNER>/<REPO>@<BRANCH>/data/status.json`

## JSON Structure
`data/calendar.json`

```json
{
  "meta": {
    "source": "InvestingCom",
    "updated_utc": "",
    "count": 0,
    "with_actual": 0
  },
  "events": [
    {
      "date_utc": "YYYY-MM-DD",
      "currency": "USD",
      "country": "United States",
      "event": "Event name",
      "actual": "",
      "forecast": "",
      "previous": "",
      "source_url": "https://www.investing.com/..."
    }
  ]
}
```

`data/status.json`

```json
{
  "status": "initializing",
  "last_update": "",
  "events_total": 0
}
```

## cTrader Integration (Example in C#)
The scraper output is designed to be consumed by cTrader add-ons/cBots.

Example: fetch `calendar.json`, then filter by `currency` and show upcoming events.

```csharp
using System;
using System.Collections.Generic;
using System.Net.Http;
using System.Text.Json;
using System.Threading.Tasks;

public class EconomicEvent
{
    public string date_utc { get; set; }
    public string currency { get; set; }
    public string country { get; set; }
    public string event { get; set; }
    public string actual { get; set; }
    public string forecast { get; set; }
    public string previous { get; set; }
    public string source_url { get; set; }
}

public class CalendarResponse
{
    public Meta meta { get; set; }
    public List<EconomicEvent> events { get; set; }
}

public class Meta
{
    public string source { get; set; }
    public string updated_utc { get; set; }
    public int count { get; set; }
    public int with_actual { get; set; }
}

public class CalendarClient
{
    private readonly HttpClient _http = new HttpClient();
    private readonly string _calendarUrl;

    public CalendarClient(string calendarUrl)
    {
        _calendarUrl = calendarUrl;
    }

    public async Task<List<EconomicEvent>> FetchEventsAsync()
    {
        var json = await _http.GetStringAsync(_calendarUrl);
        var options = new JsonSerializerOptions { PropertyNameCaseInsensitive = true };
        var parsed = JsonSerializer.Deserialize<CalendarResponse>(json, options);
        return parsed?.events ?? new List<EconomicEvent>();
    }
}
```

Filtering example:

```csharp
// var events = await client.FetchEventsAsync();
// var usdEvents = events.FindAll(e => string.Equals(e.currency, "USD", StringComparison.OrdinalIgnoreCase));
// Then decide what to do with e.actual / e.forecast / e.previous.
```

## Local run
```bash
pip install -r scripts/requirements.txt
python scripts/scraper.py
```

## Notes
- Investing.com may rate-limit scraping. The scraper has basic retry/backoff for HTTP `429`.
- The scraper currently stores `date_utc` as the parsed day header (time-of-day is not extracted).