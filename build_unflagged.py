"""
build_unflagged.py
─────────────────────────────────────────────────────────────────────────────
One-time utility. Run this after your first sweep_tweets.py run completes.

Reads tweets.js and flagged_tweets.json, then writes every tweet that wasn't
flagged as political to unflagged_tweets.json. This becomes the working list
for secondary_sweep.py.

Only needs to be run once. After that, secondary_sweep.py maintains
unflagged_tweets.json automatically.

SETUP
─────
1. Fill in TWEETS_JS_PATH below.
2. Make sure flagged_tweets.json is in the same folder.
3. Run:
       python build_unflagged.py
"""

import json
import os
import re
import sys

# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURATION
# ─────────────────────────────────────────────────────────────────────────────

# Full path to tweets.js in your unzipped Twitter archive.
TWEETS_JS_PATH = r"C:\path\to\your\twitter-archive\data\tweets.js"

FLAGGED_JSON   = "flagged_tweets.json"
UNFLAGGED_JSON = "unflagged_tweets.json"

# ─────────────────────────────────────────────────────────────────────────────


def load_tweets(path: str) -> list[dict]:
    with open(path, "r", encoding="utf-8") as f:
        raw = f.read()

    match = re.search(r"=\s*(\[.*\])\s*;?\s*$", raw, re.DOTALL)
    if not match:
        sys.exit("❌  Could not parse tweets.js — unexpected format.")

    records = json.loads(match.group(1))
    tweets = []
    for record in records:
        t = record.get("tweet", record)
        tweet_id   = t.get("id_str") or t.get("id")
        full_text  = t.get("full_text") or t.get("text", "")
        created_at = t.get("created_at", "")
        if tweet_id and full_text:
            tweets.append({
                "id":         tweet_id,
                "text":       full_text,
                "created_at": created_at,
            })
    return tweets


def main():
    if r"C:\path\to\your" in TWEETS_JS_PATH:
        sys.exit("❌  Please set TWEETS_JS_PATH to your actual tweets.js location.")

    if not os.path.exists(FLAGGED_JSON):
        sys.exit(f"❌  {FLAGGED_JSON} not found. Run sweep_tweets.py first.")

    # Load all tweets
    print(f"\n📂  Loading tweets from tweets.js ...")
    all_tweets = load_tweets(TWEETS_JS_PATH)
    print(f"    Found {len(all_tweets):,} tweets.")

    # Load flagged IDs
    with open(FLAGGED_JSON, "r", encoding="utf-8") as f:
        flagged = json.load(f)
    flagged_ids = {t["id"] for t in flagged}
    print(f"    Found {len(flagged_ids):,} flagged tweets to exclude.")

    # Build unflagged list
    unflagged = [t for t in all_tweets if t["id"] not in flagged_ids]

    # Save
    with open(UNFLAGGED_JSON, "w", encoding="utf-8") as f:
        json.dump(unflagged, f, indent=2, ensure_ascii=False)

    print(f"\n{'─'*60}")
    print(f"  Done.")
    print(f"  {len(unflagged):,} unflagged tweets written to {UNFLAGGED_JSON}.")
    print(f"  You can now run secondary_sweep.py to re-examine these.")
    print(f"{'─'*60}\n")


if __name__ == "__main__":
    main()
