"""
build_unflagged_likes.py
─────────────────────────────────────────────────────────────────────────────
One-time utility. Run this after your first sweep_likes.py run completes.

Reads like.js and flagged_likes.json, then writes every like that wasn't
flagged as political to unflagged_likes.json. This becomes the working list
for secondary_sweep_likes.py.

Only needs to be run once. After that, secondary_sweep_likes.py maintains
unflagged_likes.json automatically.

SETUP
─────
1. Fill in LIKE_JS_PATH below.
2. Make sure flagged_likes.json is in the same folder.
3. Run:
       python build_unflagged_likes.py
"""

import json
import os
import re
import sys

# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURATION
# ─────────────────────────────────────────────────────────────────────────────

# Full path to like.js in your unzipped Twitter archive.
LIKE_JS_PATH = r"C:\path\to\your\twitter-archive\data\like.js"

FLAGGED_JSON   = "flagged_likes.json"
UNFLAGGED_JSON = "unflagged_likes.json"

# ─────────────────────────────────────────────────────────────────────────────


def load_likes(path: str) -> list[dict]:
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


def main():
    if r"C:\path\to\your" in LIKE_JS_PATH:
        sys.exit("❌  Please set LIKE_JS_PATH to your actual like.js location.")

    if not os.path.exists(FLAGGED_JSON):
        sys.exit(f"❌  {FLAGGED_JSON} not found. Run sweep_likes.py first.")

    # Load all likes
    print(f"\n📂  Loading likes from like.js ...")
    all_likes = load_likes(LIKE_JS_PATH)
    print(f"    Found {len(all_likes):,} likes.")

    # Load flagged IDs
    with open(FLAGGED_JSON, "r", encoding="utf-8") as f:
        flagged = json.load(f)
    flagged_ids = {l["id"] for l in flagged}
    print(f"    Found {len(flagged_ids):,} flagged likes to exclude.")

    # Build unflagged list
    unflagged = [l for l in all_likes if l["id"] not in flagged_ids]

    # Save
    with open(UNFLAGGED_JSON, "w", encoding="utf-8") as f:
        json.dump(unflagged, f, indent=2, ensure_ascii=False)

    print(f"\n{'─'*60}")
    print(f"  Done.")
    print(f"  {len(unflagged):,} unflagged likes written to {UNFLAGGED_JSON}.")
    print(f"  You can now run secondary_sweep_likes.py to re-examine these.")
    print(f"{'─'*60}\n")


if __name__ == "__main__":
    main()
