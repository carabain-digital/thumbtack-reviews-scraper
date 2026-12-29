# How to Export Thumbtack Reviews to CSV with Python, for Several Pros

> **Good to know before you start**
>
> - We, Carabain Digital, build and sell [Thumbtack Reviews Scraper](https://apify.com/carabain-digital/thumbtack-reviews), the hosted scraper this script uses.
> - The script is free, but running it costs money on Apify: $2.60 per 1,000 reviews.
> - We are not affiliated with, endorsed by or sponsored by Thumbtack.
> - This guide was written with the help of AI.

Reading the reviews of one Thumbtack pro is easy: you open the page. It gets tedious when you follow ten of them, for example as an agency with home-service clients, or as a pro who wants to compare local competitors. You open every page again, look for what is new and copy it into a spreadsheet.

The Python script in this repository, [`fetch_new_reviews.py`](../fetch_new_reviews.py), does that work. You give it a list of Thumbtack links and it writes the reviews to one CSV file: rating, text, date and the pro's reply. When you run it again, it adds only the reviews that are not in the file yet.

It does not scrape Thumbtack from your own computer. For each link it starts an Actor, which is a hosted scraper on the Apify platform, and saves the result.

## What you need

- Python 3.11 or newer.
- An Apify account. You can [sign up here](https://console.apify.com/sign-up).
- An Apify API token. In Apify Console, go to [Settings > API & Integrations](https://console.apify.com/settings/integrations) and select **Create a new token** under **Personal API tokens**. Copy it right away, because the full token is shown only once.
- The Thumbtack links of the pros you want to follow.
- Git, but only if you want to clone this repository.

The Apify links in the [README](../README.md) are referral links; the links in this guide are not.

## Step 1: Get the files and install the Apify client

There are two ways to start. Choose one:

- **Clone this repository.** You then have the script, [`links.csv`](../links.csv) and [`requirements.txt`](../requirements.txt) right away.
- **Save the script from this guide.** You create a folder and make the two files you need yourself, in steps 2 and 3.

### Option A: Clone this repository

On macOS or Linux:

```bash
git clone https://github.com/carabain-digital/thumbtack-reviews-scraper.git
cd thumbtack-reviews-scraper
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

On Windows, in PowerShell:

```powershell
git clone https://github.com/carabain-digital/thumbtack-reviews-scraper.git
cd thumbtack-reviews-scraper
py -m pip install -r requirements.txt
```

### Option B: Start with an empty folder

On macOS or Linux:

```bash
mkdir thumbtack-reviews
cd thumbtack-reviews
python3 -m venv .venv
source .venv/bin/activate
python -m pip install "apify-client>=3.6.1,<4"
```

On Windows, in PowerShell:

```powershell
mkdir thumbtack-reviews
cd thumbtack-reviews
py -m pip install "apify-client>=3.6.1,<4"
```

## Step 2: List the pros in links.csv

Open a pro on Thumbtack and copy the address of the service page. It contains `/service/` followed by a long number.

If you cloned the repository, open the `links.csv` that is already there. Otherwise, create a file called `links.csv` in your folder. The first line must be `url`. Put one link on each line below it:

```csv
url
https://www.thumbtack.com/ca/san-francisco/handyman/be-james-team/service/485225739830198305
```

This is the example link that is also in the repository's [`links.csv`](../links.csv). Replace it with the pros you want to follow.

## Step 3: Save the script

If you cloned the repository, you already have the script and can go to step 4.

Otherwise, save this as `fetch_new_reviews.py` in the same folder as `links.csv`. It is the full text of [`fetch_new_reviews.py`](../fetch_new_reviews.py):

```python
"""Collect new Thumbtack reviews for a list of pros in one CSV file.

For every link in links.csv this script:
  1. runs the Apify Actor carabain-digital/thumbtack-reviews (a paid service),
  2. asks only for reviews since the previous successful check of that link,
  3. drops reviews that are already in reviews.csv, by review id,
  4. appends the rest to reviews.csv.

A link that fails is reported and skipped. Its last check date does not move,
so the next run covers the same period again.

Usage:
    export APIFY_TOKEN="your-token"
    python fetch_new_reviews.py links.csv
"""

import argparse
import csv
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from apify_client import ApifyClient
from apify_client.errors import UnauthorizedError

ACTOR = "carabain-digital/thumbtack-reviews"

# The columns of reviews.csv: the output fields of the Actor, except author.
FIELDS = [
    "id",
    "rating",
    "title",
    "text",
    "published_at",
    "reply",
    "replied_at",
    "source_url",
]

# Review dates have no time of day, and "today" in UTC can already be tomorrow
# for a reviewer in the US. Going back one extra day avoids gaps; the reviews
# that come back twice are removed by id.
OVERLAP = timedelta(days=1)


def read_links(path):
    """Return the unique links from the "url" column, in file order."""
    with path.open(newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if "url" not in (reader.fieldnames or []):
            raise SystemExit(f'{path} needs a header row with a column named "url".')
        urls = [(row["url"] or "").strip() for row in reader]
    return list(dict.fromkeys(url for url in urls if url))


def read_known_ids(path):
    """Return the ids of all reviews that are already saved."""
    if not path.exists():
        return set()
    with path.open(newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames != FIELDS:
            raise SystemExit(f"{path} has other columns than this script writes.")
        return {row["id"] for row in reader}


def read_last_checks(path):
    """Return {link: date of the last successful check}."""
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def write_last_checks(path, last_checks):
    """Replace the file in one step, so a crash cannot leave half a file."""
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(last_checks, indent=2), encoding="utf-8")
    temporary.replace(path)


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


def append_reviews(path, reviews):
    """Add reviews to the CSV file; write the header if the file is new."""
    is_new_file = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS, extrasaction="ignore")
        if is_new_file:
            writer.writeheader()
        writer.writerows(reviews)


def parse_arguments():
    parser = argparse.ArgumentParser(
        description="Append new Thumbtack reviews to a CSV file."
    )
    parser.add_argument("links", type=Path, nargs="?", default=Path("links.csv"))
    parser.add_argument("--output", type=Path, default=Path("reviews.csv"))
    parser.add_argument("--state", type=Path, default=Path("last_checks.json"))
    parser.add_argument(
        "--first-run-limit",
        type=int,
        default=100,
        help="maximum reviews the first time a link is checked; 0 means all",
    )
    return parser.parse_args()


def main():
    args = parse_arguments()

    token = os.environ.get("APIFY_TOKEN")
    if not token:
        raise SystemExit("Set the environment variable APIFY_TOKEN first.")

    client = ApifyClient(token)
    links = read_links(args.links)
    known_ids = read_known_ids(args.output)
    # Without the CSV file the old check dates mean nothing, so start over.
    last_checks = read_last_checks(args.state) if args.output.exists() else {}
    failed = []
    total_new = 0

    for number, url in enumerate(links, start=1):
        print(f"[{number}/{len(links)}] {url}")
        # Take the date before the run, so reviews posted meanwhile are not missed.
        today = datetime.now(timezone.utc).date().isoformat()
        try:
            reviews = fetch_reviews(
                client, url, last_checks.get(url), args.first_run_limit
            )
            new = {
                str(review["id"]): review
                for review in reviews
                if str(review["id"]) not in known_ids
            }
            # Save the reviews first and the date second. If the script stops in
            # between, the next run fetches them again and skips them by id.
            append_reviews(args.output, new.values())
            known_ids.update(new)
            last_checks[url] = today
            write_last_checks(args.state, last_checks)
        except UnauthorizedError:
            raise SystemExit("Apify rejected the token. Check APIFY_TOKEN.")
        except Exception as error:  # One bad link must not stop the others.
            failed.append(url)
            print(f"    failed: {error}", file=sys.stderr)
            continue
        total_new += len(new)
        print(f"    {len(reviews)} fetched, {len(new)} new")

    print(f"Done: {total_new} new reviews in {args.output}, {len(failed)} failed links.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
```

## Step 4: Run it

Set your token in the same terminal window. Do not put it in the script.

On macOS or Linux:

```bash
export APIFY_TOKEN="your-token"
python fetch_new_reviews.py links.csv
```

On Windows, in PowerShell:

```powershell
$env:APIFY_TOKEN="your-token"
py fetch_new_reviews.py links.csv
```

The first time a link is checked, the script asks for at most 100 reviews, newest first. That keeps the first bill predictable. Use `--first-run-limit 0` to get all reviews, or set another number.

For a small test, use separate files, so the test does not affect your real list. On Windows, start the command with `py` instead of `python`:

```bash
python fetch_new_reviews.py links.csv --first-run-limit 20 --output test.csv --state test_checks.json
```

With one link, that returns at most 20 reviews and costs at most about $0.05.

## Step 5: Add new reviews later

Run the command from step 4 again in the same folder. In a new terminal window, first set the token again. On macOS or Linux, also run `source .venv/bin/activate` first.

The script remembers the last check of each link in `last_checks.json`, so keep that file next to `reviews.csv`.

For a link it has checked before, the script asks for reviews from one day before the last check. That extra day is there because review dates have no time and time zones differ. Reviews that come back twice are recognised by their `id` and are not saved again.

If a run fails, the script saves nothing from it and leaves the check date alone. The next run covers the same period again.

## What the output looks like

The pros, links, reviews and numbers in this section are invented. A later run for two pros prints something like this:

```text
[1/2] https://www.thumbtack.com/ca/example-city/handyman/example-pro/service/000000000000000000
    3 fetched, 2 new
[2/2] https://www.thumbtack.com/ca/example-city/house-cleaning/example-cleaner/service/000000000000000001
    1 fetched, 1 new
Done: 3 new reviews in reviews.csv, 0 failed links.
```

The rows it adds to `reviews.csv` look like this, shown with the header:

```csv
id,rating,title,text,published_at,reply,replied_at,source_url
example-review-0001,5,,"Invented example: the shelves were up within an hour, and the room was left clean.",2026-01-15T00:00:00+00:00,"Invented example: thank you, happy to help again!",,https://www.thumbtack.com/ca/example-city/handyman/example-pro/service/000000000000000000
example-review-0002,3,,"Invented example: good work, but the appointment was moved twice.",2026-01-14T00:00:00+00:00,,,https://www.thumbtack.com/ca/example-city/handyman/example-pro/service/000000000000000000
example-review-0003,4,,Invented example: the kitchen was spotless.,2026-01-15T00:00:00+00:00,,,https://www.thumbtack.com/ca/example-city/house-cleaning/example-cleaner/service/000000000000000001
```

| Column | What it holds |
|---|---|
| `id` | Thumbtack's review ID, which stays the same between runs |
| `rating` | Star rating from 1 to 5, or empty if the review has no score |
| `title` | Review title, or empty when Thumbtack has none |
| `text` | Review text |
| `published_at` | Publication date; the time is always midnight UTC, because Thumbtack shows only the day |
| `reply` | The pro's public reply, or empty |
| `replied_at` | Date of the reply, or empty when Thumbtack does not publish it |
| `source_url` | The Thumbtack link from your list |

## What does it cost to export Thumbtack reviews?

The Actor charges **$2.60 per 1,000 reviews**. You pay for every review it returns, including the ones the script already has because of the extra day. The [pricing tab](https://apify.com/carabain-digital/thumbtack-reviews/pricing) shows the current price.

An example with 20 pros:

| Step | Reviews charged | Cost |
|---|---|---|
| First run, 100 reviews per pro | 2,000 | $5.20 |
| Next month, 30 new reviews in total, checked weekly | at most 60 | at most $0.16 |
| The same month, checked daily | at most 90 | at most $0.23 |

[Apify's free plan](https://apify.com/pricing) includes $5 of usage a month and needs no credit card. At this price, that is about 1,900 reviews. When the credit is used up, Apify pauses until the next month or until you upgrade.

## Limits to know about

- **Edits are not picked up.** A review that is already in the CSV is not updated or removed. A reply that is added later is missed too.
- **Older reviews stay out.** Reviews beyond the first-run limit are not fetched later. To get them, delete `reviews.csv` and `last_checks.json` and start again with a higher limit. You then pay for all fetched reviews again.
- **Names can still appear.** The script does not save the reviewer's name, but a review or reply can mention one. The Actor itself does return the name, so it is in the run's dataset in your Apify account.
- **A failed run can cost money.** Reviews it had already collected may still be charged.
- **Excel can damage the file.** Spreadsheet programs can change long IDs and dates when they save. Open a copy, because the script needs the original IDs.
- **Tokens can expire.** Tokens made in Apify Console expire after 90 days by default. Keep that in mind if you run the script on a schedule with cron or Task Scheduler.
- **It depends on Thumbtack's website.** This is not an official Thumbtack API, and a change on the site can break the scraper.
- **The law still applies.** The Actor reads publicly visible reviews, but they can contain personal data under the GDPR and similar laws. Check those rules and Thumbtack's terms for your situation. This is not legal advice.

If a link fails, the script shows the error and continues with the next one. First check that the link opens in your browser and contains `/service/` with a number.
