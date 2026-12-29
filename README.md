# Thumbtack Reviews Scraper: ratings, review text, dates and replies to CSV

A small Python script that keeps one CSV file up to date with the reviews of any list of [Thumbtack](https://www.thumbtack.com) pros. Give it the links; each time you run it, it adds the reviews that are new since the last time.

The scraping itself is done by [Thumbtack Reviews Scraper](https://apify.com/carabain-digital/thumbtack-reviews?fpr=4ijnom), an Actor (a hosted scraper) on the Apify platform.

New here? The [step-by-step guide](docs/export-thumbtack-reviews-to-csv.md) covers setup, the full script, example output, costs and limits.

> **Good to know before you start**
> - We, Carabain Digital, built and sell that Actor. The code in this repository is free, but **running it costs money on Apify**: $2.60 per 1,000 reviews.
> - This project is not affiliated with, endorsed by or sponsored by Thumbtack.
> - The Apify links in this README are referral links: we may earn a commission if you sign up through them.

## What it does

- **Collects reviews for many pros**: one Thumbtack link per line in `links.csv`.
- **Monitors for new reviews**: it remembers when each link was last checked and asks only for reviews since then.
- **Removes duplicates** by review `id`, which stays the same between runs.
- **Keeps going when a link fails**: the error is shown, the other links continue, and the failed link is tried again next time.

You could use it to follow your own reviews, report on the reputation of home-service clients, compare pros in one city, or feed review text into your own analysis.

## Quick start

You need Python 3.11 or newer and an [Apify account](https://console.apify.com/sign-up?fpr=4ijnom). Create an API token in Apify Console under [Settings > API & Integrations](https://console.apify.com/settings/integrations).

```bash
git clone https://github.com/carabain-digital/thumbtack-reviews-scraper.git
cd thumbtack-reviews-scraper
pip install -r requirements.txt
```

Set your token as an environment variable. Never put it in the code.

```bash
# macOS and Linux
export APIFY_TOKEN="your-token"

# Windows PowerShell
$env:APIFY_TOKEN="your-token"
```

Put the service pages you want to follow in `links.csv`, under the header `url`:

```csv
url
https://www.thumbtack.com/ca/san-francisco/handyman/be-james-team/service/485225739830198305
```

Then run:

```bash
python fetch_new_reviews.py links.csv
```

The reviews are in `reviews.csv`. Run the same command again later to add only what is new.

### Options

| Option | Default | Meaning |
|---|---|---|
| `--first-run-limit` | `100` | Maximum number of reviews the first time a link is checked, newest first. `0` means all reviews |
| `--output` | `reviews.csv` | The file the reviews are added to |
| `--state` | `last_checks.json` | The file that remembers the last check of each link |

The limit protects you from an unexpected bill on the first run. Older reviews beyond the limit are not fetched later. To get them, delete `reviews.csv` and `last_checks.json` and start again with a higher limit; you then pay for all fetched reviews again.

## How the script works

The Actor takes one link per run, so [`fetch_new_reviews.py`](fetch_new_reviews.py) starts one run per link. This is the core:

```python
def fetch_reviews(client, url, last_check, first_run_limit):
    """Run the Actor for one link and return its reviews as dictionaries."""
    run_input = {"url": url}
    if last_check:
        # No limit here: with a limit, older new reviews could be missed.
        cutoff = date.fromisoformat(last_check) - OVERLAP
        run_input["cutoff_date"] = cutoff.isoformat()
    elif first_run_limit:
        run_input["limit"] = first_run_limit

    run = client.actor(ACTOR).call(run_input=run_input, logger=None)
    if run is None:
        raise RuntimeError("Apify returned no run")
    if run.status != "SUCCEEDED":
        # Do not save a partial result: it would hide the missing reviews.
        raise RuntimeError(f"run {run.id} ended as {run.status}: {run.status_message}")
    return list(client.dataset(run.default_dataset_id).iterate_items())
```

Three choices are worth copying if you write your own version:

1. **One day of overlap.** Review dates have no time of day, and time zones differ. The script therefore asks for reviews from one day before the last check and removes the repeats by `id`.
2. **Reviews first, date second.** The check date is saved only after the reviews are in the CSV. If the script stops halfway, the next run fetches that period again.
3. **No partial results.** If a run does not succeed, nothing from it is saved and the check date stays where it was.

## Input

To try the Actor without the script, send [`input.json`](input.json) to the Apify API:

```bash
curl -X POST "https://api.apify.com/v2/actors/carabain-digital~thumbtack-reviews/run-sync-get-dataset-items" \
  -H "Authorization: Bearer $APIFY_TOKEN" \
  -H "Content-Type: application/json" \
  -d @input.json
```

```json
{
  "url": "https://www.thumbtack.com/ca/san-francisco/handyman/be-james-team/service/485225739830198305",
  "limit": 20,
  "cutoff_date": "2026-01-01"
}
```

This returns at most 20 reviews, so it costs at most about $0.05. This API call waits for up to 300 seconds; use the script for larger jobs.

| Field | Type | Required | Description |
|---|---|---|---|
| `url` | string | yes | The pro's service page on Thumbtack, starting with `https://` |
| `limit` | integer | no | Stop after this many reviews, newest first. Leave it out for all reviews |
| `cutoff_date` | string | no | Skip reviews published before this date (`YYYY-MM-DD`) |
| `aiAnalysis` | boolean | no | Adds sentiment, a score, topics and a summary to reviews with text. Paid add-on: $3 per 1,000 analysed reviews. Default `false` |
| `proxyConfiguration` | object | no | Thumbtack normally works without a proxy. Set it only if runs get blocked |

The script uses `url`, `limit` and `cutoff_date`.

## Output

Each review is one object. This sample is **invented**; [`sample-output.json`](sample-output.json) has more.

```json
{
  "id": "example-review-0001",
  "author": "Example Reviewer A",
  "rating": 5,
  "title": null,
  "text": "Invented example: the shelves were up within an hour and the room was left clean.",
  "published_at": "2026-01-15T00:00:00+00:00",
  "reply": "Invented example: thank you, happy to help again!",
  "replied_at": null,
  "source_url": "https://www.thumbtack.com/ca/example-city/handyman/example-pro/service/000000000000000000"
}
```

`reviews.csv` has the same fields as columns, except author: the script does not save reviewer names. A `null` becomes an empty cell.

| Field | Description |
|---|---|
| `id` | Thumbtack's review ID. It stays the same between runs |
| `author` | Name of the reviewer as shown on Thumbtack |
| `rating` | Star rating from 1 to 5, or `null` if the review has no score |
| `title` | Review title, or `null` when Thumbtack has none |
| `text` | Review text |
| `published_at` | Publication date in ISO 8601. Thumbtack shows only the day, so the time is always midnight UTC |
| `reply` | The pro's public reply, or `null` |
| `replied_at` | Date of the reply, or `null` when Thumbtack does not publish it |
| `source_url` | The Thumbtack link you scraped |

With `aiAnalysis` on, the Actor also returns `ai_sentiment`, `ai_score`, `ai_topics` and `ai_summary`. The script does not ask for these.

## How much does it cost to scrape Thumbtack reviews?

The Actor charges per review it returns: **$2.60 per 1,000 reviews**. See the [Pricing tab](https://apify.com/carabain-digital/thumbtack-reviews/pricing?fpr=4ijnom) for current prices.

Example: you follow 20 pros and check them every day.

| Step | Reviews charged | Cost |
|---|---|---|
| First run, 20 pros with 100 reviews each | 2,000 | $5.20 |
| Next month, 30 new reviews in total | at most 90 | at most $0.23 |

Why 90 and not 30? You also pay for reviews that come back because of the one-day overlap. With a daily check, a new review can be returned up to three times. With a weekly check it is at most twice.

## FAQ

### Can I use this as a Thumbtack reviews API?

Yes. The `curl` command above sends one Thumbtack link and returns the reviews as JSON. It is Apify's API running our Actor, not an API from Thumbtack.

### Can I scrape several Thumbtack pros at once?

Yes, put them all in `links.csv`. The Actor handles one link per run, so the script starts the runs one after another.

### How do I monitor Thumbtack reviews automatically?

Run the script on a schedule, for example with cron on Linux and macOS or Task Scheduler on Windows. Keep `reviews.csv` and `last_checks.json` in place between runs.

### Do I need a Thumbtack account or a proxy?

No. The Actor reads publicly visible reviews and normally works without a proxy.

### What happens when a link fails?

The script prints the error, continues with the next link and ends with exit code 1. An error about invalid input or a page that was not found usually means the link is wrong. Reviews that a failed run had already collected may still be charged.

### Does it notice edited or deleted reviews?

No. A review that is already in the CSV is not updated or removed, and a reply that is added later is not picked up.

### Can I open reviews.csv in Excel?

Yes, but open a copy. Spreadsheet programs can change long IDs and dates when they save, and the script needs the original IDs to recognise duplicates.

### Is it legal to scrape Thumbtack reviews?

That depends on where you are and what you do with the data. The Actor collects only publicly visible reviews and the script does not save reviewer names, but review texts and replies can still contain personal data under the GDPR and similar laws. Collect and keep them only if you have a legitimate reason, and ask a lawyer if you are unsure. This is not legal advice.

## Support

- **The script or this README:** open an [issue in this repository](https://github.com/carabain-digital/thumbtack-reviews-scraper/issues).
- **The Actor, a failed run or a missing field:** use the [Issues tab on Apify](https://apify.com/carabain-digital/thumbtack-reviews/issues?fpr=4ijnom).

Do you work with an AI coding agent? Our [apify-agent-skills](https://github.com/carabain-digital/apify-agent-skills) repository has a skill for this Actor.

## License

The code in this repository is available under the [MIT License](LICENSE). The license does not cover the Actor or the reviews you collect.
