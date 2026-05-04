"""
secondary_sweep.py
─────────────────────────────────────────────────────────────────────────────
Re-examines unflagged_tweets.json to catch any political tweets that were
missed in previous sweeps. Moves newly flagged tweets to flagged_tweets.json
and removes them from unflagged_tweets.json.

Run this as many times as you like. Each run chips away at the unflagged list.
When it stops finding new political tweets, you're done.

SETUP
─────
1. Install dependencies (run once):
       pip install anthropic

2. Fill in your Anthropic API key below.

3. Make sure both flagged_tweets.json and unflagged_tweets.json exist
   (run sweep_tweets.py and build_unflagged.py first).

4. Run:
       python secondary_sweep.py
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

FLAGGED_JSON   = "flagged_tweets.json"
UNFLAGGED_JSON = "unflagged_tweets.json"

# How many tweets to send to Claude in one batch (keep ≤ 50)
BATCH_SIZE = 25

# ─────────────────────────────────────────────────────────────────────────────


def load_json_file(path: str, default):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json_file(path: str, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def classify_batch(tweets: list[dict], api_key: str) -> list[dict]:
    """Ask Claude to flag political tweets."""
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
    if "YOUR_ANTHROPIC_API_KEY_HERE" in ANTHROPIC_API_KEY:
        sys.exit("❌  Please fill in your Anthropic API key in the CONFIGURATION section.")

    if not os.path.exists(UNFLAGGED_JSON):
        sys.exit(f"❌  {UNFLAGGED_JSON} not found. Run build_unflagged.py first.")

    # ── Load state ─────────────────────────────────────────────────────────
    unflagged    = load_json_file(UNFLAGGED_JSON, [])
    flagged      = load_json_file(FLAGGED_JSON, [])
    flagged_ids  = {t["id"] for t in flagged}

    if not unflagged:
        print("\n✅  unflagged_tweets.json is empty — nothing left to sweep.")
        return

    print(f"\n📂  Loaded {len(unflagged):,} unflagged tweets to re-examine.")
    print(f"    {len(flagged):,} tweets currently in flagged list.\n")

    # ── Classify in batches ────────────────────────────────────────────────
    print("🤖  Re-classifying with Claude ...\n")

    total_batches = (len(unflagged) + BATCH_SIZE - 1) // BATCH_SIZE
    newly_flagged = 0

    for i in range(0, len(unflagged), BATCH_SIZE):
        batch     = unflagged[i : i + BATCH_SIZE]
        batch_num = i // BATCH_SIZE + 1
        print(f"    Batch {batch_num}/{total_batches} ({len(batch)} tweets) ...", end=" ", flush=True)

        classified = classify_batch(batch, ANTHROPIC_API_KEY)
        political_in_batch = [t for t in classified if t["political"]]
        print(f"flagged {len(political_in_batch)} as political.")

        # Move newly flagged tweets from unflagged → flagged
        for t in political_in_batch:
            if t["id"] not in flagged_ids:
                flagged.append({
                    "id":         t["id"],
                    "text":       t["text"],
                    "created_at": t["created_at"],
                })
                flagged_ids.add(t["id"])
                newly_flagged += 1

        # Save progress after every batch
        save_json_file(FLAGGED_JSON, flagged)
        time.sleep(0.3)

    # Remove all newly flagged tweets from the unflagged list and save
    flagged_ids_updated = {t["id"] for t in flagged}
    unflagged = [t for t in unflagged if t["id"] not in flagged_ids_updated]
    save_json_file(UNFLAGGED_JSON, unflagged)

    # ── Summary ────────────────────────────────────────────────────────────
    print(f"\n{'─'*60}")
    print(f"  Secondary sweep complete.")
    print(f"  {newly_flagged} newly flagged tweets moved to {FLAGGED_JSON}.")
    print(f"  {len(unflagged):,} tweets remaining in {UNFLAGGED_JSON}.")
    print(f"  {len(flagged):,} total tweets flagged for deletion.")
    if newly_flagged == 0:
        print(f"\n  No new political tweets found — you may be done sweeping!")
    else:
        print(f"\n  Run secondary_sweep.py again to check for more.")
    print(f"{'─'*60}\n")


if __name__ == "__main__":
    main()
