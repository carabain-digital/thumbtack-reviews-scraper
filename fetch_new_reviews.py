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
