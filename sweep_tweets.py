"""
sweep_tweets.py
─────────────────────────────────────────────────────────────────────────────
Reads your Twitter archive, classifies each tweet as political or not using
Claude, and saves results to two files:

  flagged_tweets.json   — tweets identified as political, ready for deletion
  processed_ids.json    — all tweet IDs already classified (skipped on future runs)

This script never touches the X API. Run it once (or multiple times) to build
your flagged list, then use delete_tweets.py to actually remove them.

SETUP
─────
1. Install dependencies (run once):
       pip install anthropic

2. Fill in your credentials below.

3. Run:
       python sweep_tweets.py
"""

import json
import os
import re
import sys
import time

# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURATION
# ─────────────────────────────────────────────────────────────────────────────

ANTHROPIC_API_KEY = "YOUR_ANTHROPIC_API_KEY_HERE"

# Full path to tweets.js in your unzipped Twitter archive.
TWEETS_JS_PATH = r"C:\path\to\your\twitter-archive\data\tweets.js"

# These files will be created in the same folder you run the script from.
FLAGGED_JSON       = "flagged_tweets.json"
PROCESSED_IDS_JSON = "processed_ids.json"

# How many tweets to send to Claude in one batch (keep ≤ 50)
BATCH_SIZE = 25

# ─────────────────────────────────────────────────────────────────────────────


def load_tweets(path: str) -> list[dict]:
    """Parse tweets.js — Twitter wraps the JSON in a JS assignment."""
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


def load_json_file(path: str, default):
    """Load a JSON file, returning default if it doesn't exist."""
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json_file(path: str, data):
    """Save data to a JSON file."""
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def classify_batch(tweets: list[dict], api_key: str) -> list[dict]:
    """Ask Claude to flag political tweets. Returns list with 'political' bool added."""
    import anthropic

    client = anthropic.Anthropic(api_key=api_key)

    numbered = "\n\n".join(
        f'[{i+1}] ID:{t["id"]}\n{t["text"]}'
        for i, t in enumerate(tweets)
    )

    prompt = f"""You are helping a user clean up their Twitter account before a vetting process by a conservative, Trump-aligned organisation. Your job is to flag any tweet that could reflect negatively on the user in the eyes of someone who strongly supports Donald Trump and his political movement.

Flag a tweet as POLITICAL (true) if it:
- Criticises or mocks Donald Trump, his family, or close associates (e.g. Elon Musk, JD Vance, Ron DeSantis)
- Expresses support for Democratic politicians or left-leaning figures (e.g. Biden, Obama, Harris, Bernie Sanders)
- Takes anti-conservative or anti-Republican positions on any issue
- Supports policies opposed by Trump or MAGA (e.g. stricter gun control, open borders, defunding police, pro-choice positions)
- Uses language or hashtags associated with left-wing or progressive movements (e.g. #BlackLivesMatter, #MeToo, #Resist)
- Mocks, criticises, or dismisses conservative values, religion, or rural/working-class Americans
- Expresses sympathy for groups or causes that Trump's base views negatively
- Could be read as hostile to Mar-a-Lago, the Trump brand, or MAGA culture
- Is broadly anti-establishment or anti-patriotic in a way a conservative might find offensive
- Discusses race, gender, or social justice in a progressive framing

When in doubt, flag it. It is better to over-flag than to miss something that could cause problems.

A tweet is NOT political (false) only if it is clearly and unambiguously:
- Personal life, travel, food, entertainment, sports, or technology with no political angle
- A neutral factual statement with zero political framing

Respond ONLY with a valid JSON array. One object per tweet, in order.
Each object must have exactly two keys:
  "id": the tweet ID string
  "political": true or false

Example output format:
[{{"id": "123", "political": true}}, {{"id": "456", "political": false}}]

Tweets to classify:

{numbered}"""

    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1000,
        messages=[{"role": "user", "content": prompt}],
    )

    raw = response.content[0].text.strip()
    raw = re.sub(r"^```json\s*", "", raw)
    raw = re.sub(r"^```\s*",     "", raw)
    raw = re.sub(r"\s*```$",     "", raw)

    try:
        results = json.loads(raw)
    except json.JSONDecodeError:
        print(f"  ⚠️  Could not parse Claude response for this batch — skipping.")
        print(f"     Raw response: {raw[:300]}")
        return [dict(t, political=False) for t in tweets]

    result_map = {r["id"]: r["political"] for r in results}
    return [dict(t, political=result_map.get(t["id"], False)) for t in tweets]


def main():
    # ── Validate config ────────────────────────────────────────────────────
    if "YOUR_ANTHROPIC_API_KEY_HERE" in ANTHROPIC_API_KEY:
        sys.exit("❌  Please fill in your Anthropic API key in the CONFIGURATION section.")

    if r"C:\path\to\your" in TWEETS_JS_PATH:
        sys.exit("❌  Please set TWEETS_JS_PATH to your actual tweets.js location.")

    # ── Load archive ───────────────────────────────────────────────────────
    print(f"\n📂  Loading tweets from tweets.js ...")
    all_tweets = load_tweets(TWEETS_JS_PATH)
    print(f"    Found {len(all_tweets):,} tweets in archive.")

    # ── Load existing state ────────────────────────────────────────────────
    processed_ids  = set(load_json_file(PROCESSED_IDS_JSON, []))
    flagged_tweets = load_json_file(FLAGGED_JSON, [])
    flagged_ids    = {t["id"] for t in flagged_tweets}

    # ── Filter to unprocessed tweets only ─────────────────────────────────
    unprocessed = [t for t in all_tweets if t["id"] not in processed_ids]

    if not unprocessed:
        print(f"\n✅  All tweets have already been swept. Nothing new to classify.")
        print(f"    {len(flagged_tweets)} tweets currently flagged for deletion in {FLAGGED_JSON}.")
        return

    print(f"    {len(processed_ids):,} already processed, {len(unprocessed):,} new tweets to classify.\n")

    # ── Classify in batches ────────────────────────────────────────────────
    print("🤖  Classifying with Claude ...\n")

    total_batches = (len(unprocessed) + BATCH_SIZE - 1) // BATCH_SIZE
    newly_flagged = 0

    for i in range(0, len(unprocessed), BATCH_SIZE):
        batch     = unprocessed[i : i + BATCH_SIZE]
        batch_num = i // BATCH_SIZE + 1
        print(f"    Batch {batch_num}/{total_batches} ({len(batch)} tweets) ...", end=" ", flush=True)

        classified = classify_batch(batch, ANTHROPIC_API_KEY)
        political_in_batch = [t for t in classified if t["political"]]
        print(f"flagged {len(political_in_batch)} as political.")

        # Add newly flagged tweets (avoid duplicates)
        for t in political_in_batch:
            if t["id"] not in flagged_ids:
                flagged_tweets.append({
                    "id":         t["id"],
                    "text":       t["text"],
                    "created_at": t["created_at"],
                })
                flagged_ids.add(t["id"])
                newly_flagged += 1

        # Mark all tweets in this batch as processed
        for t in classified:
            processed_ids.add(t["id"])

        # Save progress after every batch in case of interruption
        save_json_file(PROCESSED_IDS_JSON, list(processed_ids))
        save_json_file(FLAGGED_JSON, flagged_tweets)

        time.sleep(0.3)

    # ── Summary ────────────────────────────────────────────────────────────
    print(f"\n{'─'*60}")
    print(f"  Sweep complete.")
    print(f"  {len(unprocessed):,} tweets classified this run.")
    print(f"  {newly_flagged} newly flagged as political.")
    print(f"  {len(flagged_tweets)} total tweets in {FLAGGED_JSON} awaiting deletion.")
    print(f"{'─'*60}")
    print(f"\n  Run delete_tweets.py when you're ready to delete.\n")


if __name__ == "__main__":
    main()
