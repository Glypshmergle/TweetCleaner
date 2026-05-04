"""
sweep_likes.py
─────────────────────────────────────────────────────────────────────────────
Reads your Twitter archive's like.js, classifies each liked tweet as
political or not using Claude, and saves results to two files:

  flagged_likes.json      — likes identified as political, ready for unliking
  processed_like_ids.json — all like IDs already classified (skipped on future runs)

This script never touches the X API. Run it once (or multiple times) to build
your flagged list, then use unlike_nuke.py to actually remove them.

SETUP
─────
1. Install dependencies (run once):
       pip install anthropic

2. Fill in your credentials below.

3. Run:
       python sweep_likes.py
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

# Full path to like.js in your unzipped Twitter archive.
LIKE_JS_PATH = r"C:\path\to\your\twitter-archive\data\like.js"

# These files will be created in the same folder you run the script from.
FLAGGED_JSON       = "flagged_likes.json"
PROCESSED_IDS_JSON = "processed_like_ids.json"

# How many likes to send to Claude in one batch (keep ≤ 50)
BATCH_SIZE = 25

# ─────────────────────────────────────────────────────────────────────────────


def load_likes(path: str) -> list[dict]:
    """Parse like.js — Twitter wraps the JSON in a JS assignment."""
    with open(path, "r", encoding="utf-8") as f:
        raw = f.read()

    match = re.search(r"=\s*(\[.*\])\s*;?\s*$", raw, re.DOTALL)
    if not match:
        sys.exit("❌  Could not parse like.js — unexpected format.")

    records = json.loads(match.group(1))

    likes = []
    for record in records:
        l = record.get("like", record)
        tweet_id  = l.get("tweetId")
        full_text = l.get("fullText", "")
        url       = l.get("expandedUrl", "")
        if tweet_id:
            likes.append({
                "id":   tweet_id,
                "text": full_text,
                "url":  url,
            })

    return likes


def load_json_file(path: str, default):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json_file(path: str, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def classify_batch(likes: list[dict], api_key: str) -> list[dict]:
    """Ask Claude to flag political likes."""
    import anthropic

    client = anthropic.Anthropic(api_key=api_key)

    numbered = "\n\n".join(
        f'[{i+1}] ID:{l["id"]}\n{l["text"] if l["text"] else "[no text — link only]"}'
        for i, l in enumerate(likes)
    )

    prompt = f"""You are helping a user clean up their Twitter likes before a vetting process by a conservative, Trump-aligned organisation. Your job is to flag any liked tweet that could reflect negatively on the user in the eyes of someone who strongly supports Donald Trump and his political movement.

Flag a like as POLITICAL (true) if the liked tweet:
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
Additionally, if a liked tweet has no text (marked as "[no text — link only]"), flag it as political=true automatically. The content cannot be evaluated and it is safer to remove it.

A like is NOT political (false) only if the liked tweet is clearly and unambiguously:
- Personal life, travel, food, entertainment, sports, or technology with no political angle
- A neutral factual statement with zero political framing

Respond ONLY with a valid JSON array. One object per like, in order.
Each object must have exactly two keys:
  "id": the tweet ID string
  "political": true or false

Example output format:
[{{"id": "123", "political": true}}, {{"id": "456", "political": false}}]

Liked tweets to classify:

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
        return [dict(l, political=False) for l in likes]

    result_map = {r["id"]: r["political"] for r in results}
    return [dict(l, political=result_map.get(l["id"], False)) for l in likes]


def main():
    if "YOUR_ANTHROPIC_API_KEY_HERE" in ANTHROPIC_API_KEY:
        sys.exit("❌  Please fill in your Anthropic API key in the CONFIGURATION section.")

    if r"C:\path\to\your" in LIKE_JS_PATH:
        sys.exit("❌  Please set LIKE_JS_PATH to your actual like.js location.")

    # ── Load archive ───────────────────────────────────────────────────────
    print(f"\n📂  Loading likes from like.js ...")
    all_likes = load_likes(LIKE_JS_PATH)
    print(f"    Found {len(all_likes):,} likes in archive.")

    # ── Load existing state ────────────────────────────────────────────────
    processed_ids  = set(load_json_file(PROCESSED_IDS_JSON, []))
    flagged_likes  = load_json_file(FLAGGED_JSON, [])
    flagged_ids    = {l["id"] for l in flagged_likes}

    # ── Filter to unprocessed likes only ──────────────────────────────────
    unprocessed = [l for l in all_likes if l["id"] not in processed_ids]

    if not unprocessed:
        print(f"\n✅  All likes have already been swept. Nothing new to classify.")
        print(f"    {len(flagged_likes)} likes currently flagged for unliking in {FLAGGED_JSON}.")
        return

    print(f"    {len(processed_ids):,} already processed, {len(unprocessed):,} new likes to classify.\n")

    # ── Classify in batches ────────────────────────────────────────────────
    print("🤖  Classifying with Claude ...\n")

    total_batches = (len(unprocessed) + BATCH_SIZE - 1) // BATCH_SIZE
    newly_flagged = 0

    for i in range(0, len(unprocessed), BATCH_SIZE):
        batch     = unprocessed[i : i + BATCH_SIZE]
        batch_num = i // BATCH_SIZE + 1
        print(f"    Batch {batch_num}/{total_batches} ({len(batch)} likes) ...", end=" ", flush=True)

        classified = classify_batch(batch, ANTHROPIC_API_KEY)
        political_in_batch = [l for l in classified if l["political"]]
        print(f"flagged {len(political_in_batch)} as political.")

        for l in political_in_batch:
            if l["id"] not in flagged_ids:
                flagged_likes.append({
                    "id":   l["id"],
                    "text": l["text"],
                    "url":  l["url"],
                })
                flagged_ids.add(l["id"])
                newly_flagged += 1

        for l in classified:
            processed_ids.add(l["id"])

        save_json_file(PROCESSED_IDS_JSON, list(processed_ids))
        save_json_file(FLAGGED_JSON, flagged_likes)

        time.sleep(0.3)

    # ── Summary ────────────────────────────────────────────────────────────
    print(f"\n{'─'*60}")
    print(f"  Sweep complete.")
    print(f"  {len(unprocessed):,} likes classified this run.")
    print(f"  {newly_flagged} newly flagged as political.")
    print(f"  {len(flagged_likes)} total likes in {FLAGGED_JSON} awaiting unliking.")
    print(f"{'─'*60}")
    print(f"\n  Run unlike_nuke.py when you're ready to unlike.\n")


if __name__ == "__main__":
    main()
