"""
secondary_sweep_likes.py
─────────────────────────────────────────────────────────────────────────────
Re-examines unflagged_likes.json to catch any political likes that were
missed in previous sweeps. Moves newly flagged likes to flagged_likes.json
and removes them from unflagged_likes.json.

Run this as many times as you like. Each run chips away at the unflagged list.
When it stops finding new political likes, you're done.

SETUP
─────
1. Install dependencies (run once):
       pip install anthropic

2. Fill in your Anthropic API key below.

3. Make sure both flagged_likes.json and unflagged_likes.json exist
   (run sweep_likes.py and build_unflagged_likes.py first).

4. Run:
       python secondary_sweep_likes.py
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

FLAGGED_JSON   = "flagged_likes.json"
UNFLAGGED_JSON = "unflagged_likes.json"

# How many likes to send to Claude in one batch (keep ≤ 50)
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

    if not os.path.exists(UNFLAGGED_JSON):
        sys.exit(f"❌  {UNFLAGGED_JSON} not found. Run build_unflagged_likes.py first.")

    # ── Load state ─────────────────────────────────────────────────────────
    unflagged   = load_json_file(UNFLAGGED_JSON, [])
    flagged     = load_json_file(FLAGGED_JSON, [])
    flagged_ids = {l["id"] for l in flagged}

    if not unflagged:
        print("\n✅  unflagged_likes.json is empty — nothing left to sweep.")
        return

    print(f"\n📂  Loaded {len(unflagged):,} unflagged likes to re-examine.")
    print(f"    {len(flagged):,} likes currently in flagged list.\n")

    # ── Classify in batches ────────────────────────────────────────────────
    print("🤖  Re-classifying with Claude ...\n")

    total_batches      = (len(unflagged) + BATCH_SIZE - 1) // BATCH_SIZE
    newly_flagged      = 0
    newly_flagged_likes = []

    for i in range(0, len(unflagged), BATCH_SIZE):
        batch     = unflagged[i : i + BATCH_SIZE]
        batch_num = i // BATCH_SIZE + 1
        print(f"    Batch {batch_num}/{total_batches} ({len(batch)} likes) ...", end=" ", flush=True)

        classified = classify_batch(batch, ANTHROPIC_API_KEY)
        political_in_batch = [l for l in classified if l["political"]]
        print(f"flagged {len(political_in_batch)} as political.")

        for l in political_in_batch:
            if l["id"] not in flagged_ids:
                flagged.append({
                    "id":   l["id"],
                    "text": l["text"],
                    "url":  l["url"],
                })
                flagged_ids.add(l["id"])
                newly_flagged += 1
                newly_flagged_likes.append(l)

        save_json_file(FLAGGED_JSON, flagged)
        time.sleep(0.3)

    # Remove newly flagged from unflagged list and save
    flagged_ids_updated = {l["id"] for l in flagged}
    unflagged = [l for l in unflagged if l["id"] not in flagged_ids_updated]
    save_json_file(UNFLAGGED_JSON, unflagged)

    # ── Summary ────────────────────────────────────────────────────────────
    print(f"\n{'─'*60}")
    print(f"  Secondary sweep complete.")
    print(f"  {newly_flagged} newly flagged likes moved to {FLAGGED_JSON}.")
    print(f"  {len(unflagged):,} likes remaining in {UNFLAGGED_JSON}.")
    print(f"  {len(flagged):,} total likes flagged for unliking.")
    if newly_flagged == 0:
        print(f"\n  No new political likes found — you may be done sweeping!")
    else:
        print(f"\n  Run secondary_sweep_likes.py again to check for more.")

    # ── Sample of newly flagged likes ─────────────────────────────────────
    if newly_flagged_likes:
        print(f"\n  Sample of newly flagged likes (up to 15):\n")
        for l in newly_flagged_likes[:15]:
            display = l["text"].replace("\n", " ") if l["text"] else "[no text]"
            if len(display) > 120:
                display = display[:117] + "..."
            print(f"    {display}")

    print(f"{'─'*60}\n")


if __name__ == "__main__":
    main()
