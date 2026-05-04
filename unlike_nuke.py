"""
unlike_nuke.py
─────────────────────────────────────────────────────────────────────────────
Reads flagged_likes.json, unlikes tweets in bursts, and automatically
schedules itself to run again the next day until the list is empty.

Rate limit handling:
  - 15-minute window: bursts of 45, then pauses for window to reset
  - Daily cap: stops cleanly at 950 unlikes per day
  - Auto-restarts at 11:30 UTC (3:30am PST) each day
  - Random 1-3s jitter between requests to reduce spam signals

Just run the script once and leave it — it will keep going across multiple
days until flagged_likes.json is empty.

SETUP
─────
1. Install dependencies (run once):
       pip install requests requests-oauthlib

2. Fill in your X API credentials below.

3. Make sure flagged_likes.json exists (run sweep_likes.py first).

4. Run:
       python unlike_nuke.py
"""

import datetime
import json
import os
import random
import sys
import time

# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURATION
# ─────────────────────────────────────────────────────────────────────────────

TWITTER_API_KEY             = "YOUR_CONSUMER_KEY_HERE"
TWITTER_API_SECRET          = "YOUR_CONSUMER_SECRET_HERE"
TWITTER_ACCESS_TOKEN        = "YOUR_ACCESS_TOKEN_HERE"
TWITTER_ACCESS_TOKEN_SECRET = "YOUR_ACCESS_TOKEN_SECRET_HERE"

# Your Twitter user ID — found in your archive's data/account.js
TWITTER_USER_ID = "YOUR_TWITTER_USER_ID_HERE"

# This file is created by sweep_likes.py
FLAGGED_JSON = "flagged_likes.json"

# Daily cap safety margin — stop before hitting the hard 1,000/day limit
DAILY_CAP = 950

# Burst size — how many unlikes before pausing for the 15-min window to reset
BURST_SIZE = 45

# Pause between bursts (seconds) — 16 minutes to safely clear the window
BURST_PAUSE = 960

# Jitter range between individual requests (seconds)
JITTER_MIN = 1
JITTER_MAX = 3

# Daily reset time in UTC (hour, minute) — 11:30 UTC = 3:30am PST
RESET_HOUR_UTC   = 11
RESET_MINUTE_UTC = 30

# ─────────────────────────────────────────────────────────────────────────────


def load_flagged(path: str) -> list[dict]:
    if not os.path.exists(path):
        sys.exit(f"❌  {path} not found. Run sweep_likes.py first.")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_flagged(path: str, likes: list[dict]):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(likes, f, indent=2, ensure_ascii=False)


def next_reset_time() -> datetime.datetime:
    """Return the next 11:30 UTC datetime."""
    now = datetime.datetime.now(datetime.timezone.utc)
    today_reset = now.replace(
        hour=RESET_HOUR_UTC, minute=RESET_MINUTE_UTC, second=0, microsecond=0
    )
    if now >= today_reset:
        # Already past today's reset — use tomorrow's
        return today_reset + datetime.timedelta(days=1)
    return today_reset


def wait_until_reset():
    """Sleep until the next 11:30 UTC reset, printing a countdown."""
    target = next_reset_time()
    now = datetime.datetime.now(datetime.timezone.utc)
    wait_seconds = (target - now).total_seconds()

    local_target = target.astimezone().strftime("%I:%M %p %Z")
    print(f"\n{'─'*60}")
    print(f"  💤  Daily cap reached. Sleeping until {target.strftime('%H:%M UTC')} ({local_target}).")
    print(f"      That's {int(wait_seconds // 3600)}h {int((wait_seconds % 3600) // 60)}m from now.")
    print(f"{'─'*60}\n")

    # Sleep in chunks so we can print a reminder each hour
    while True:
        now = datetime.datetime.now(datetime.timezone.utc)
        remaining = (target - now).total_seconds()
        if remaining <= 0:
            break
        chunk = min(remaining, 3600)
        time.sleep(chunk)
        remaining -= chunk
        if remaining > 60:
            hrs = int(remaining // 3600)
            mins = int((remaining % 3600) // 60)
            print(f"  ⏰  {hrs}h {mins}m until next run ...", flush=True)

    print(f"\n  ✅  Reset time reached — starting new session.\n")


def unlike_tweet(user_id: str, tweet_id: str, oauth) -> tuple[bool, str, object]:
    url = f"https://api.twitter.com/2/users/{user_id}/likes/{tweet_id}"
    response = oauth.delete(url)

    if response.status_code == 200:
        return True, "unliked", response
    elif response.status_code == 404:
        return False, "already_gone", response
    elif response.status_code == 429:
        remaining = response.headers.get("x-rate-limit-remaining", "0")
        if int(remaining) > 0:
            return False, "daily_cap", response
        else:
            return False, "window_cap", response
    else:
        return False, f"{response.status_code} {response.text[:120]}", response


def wait_for_window_reset(response):
    """Wait for the 15-minute window to reset."""
    reset_timestamp = response.headers.get("x-rate-limit-reset")
    if reset_timestamp:
        reset_time = int(reset_timestamp)
        now = int(time.time())
        wait_seconds = max(reset_time - now + 5, 60)
        reset_str = datetime.datetime.fromtimestamp(reset_time).strftime("%H:%M:%S")
        print(f"\n  ⏳  15-min window cap. Waiting until {reset_str} ({wait_seconds}s) ...\n", flush=True)
        time.sleep(wait_seconds)
    else:
        print(f"\n  ⏳  15-min window cap. Waiting 16 minutes ...\n", flush=True)
        time.sleep(BURST_PAUSE)


def run_session(oauth) -> tuple[int, int, int]:
    """
    Run one day's session of unlikes. Returns (unliked, already_gone, failed).
    Stops at DAILY_CAP or when flagged_likes.json is empty.
    """
    flagged = load_flagged(FLAGGED_JSON)

    if not flagged:
        return 0, 0, 0

    print(f"  📋  {len(flagged)} likes remaining. Unliking up to {DAILY_CAP} today.\n")

    unliked_today = 0
    already_gone  = 0
    failed        = 0
    burst_count   = 0
    total         = len(flagged)
    session_start = time.time()

    for l in list(flagged):
        if unliked_today >= DAILY_CAP:
            print(f"\n  ✋  Daily cap of {DAILY_CAP} reached.")
            break

        if burst_count >= BURST_SIZE:
            print(f"\n  ⏸️   Burst of {BURST_SIZE} complete — pausing {BURST_PAUSE//60} min for window reset ...\n")
            time.sleep(BURST_PAUSE)
            burst_count = 0

        display = (l["text"].replace("\n", " ") if l["text"] else "[no text]")[:80]
        print(f"  [{unliked_today + already_gone + failed + 1}/{total}] {display} ...", end=" ", flush=True)

        success, reason, response = unlike_tweet(TWITTER_USER_ID, l["id"], oauth)

        if success:
            print("✓")
            unliked_today += 1
            burst_count += 1
            flagged.remove(l)
            save_flagged(FLAGGED_JSON, flagged)

        elif reason == "already_gone":
            print("⚠️  already gone")
            already_gone += 1
            burst_count += 1
            flagged.remove(l)
            save_flagged(FLAGGED_JSON, flagged)

        elif reason == "daily_cap":
            print(f"\n  ✋  Daily cap hit after {unliked_today} unlikes.")
            break

        elif reason == "window_cap":
            print("⏳  window cap — pausing ...")
            wait_for_window_reset(response)
            burst_count = 0
            success2, reason2, response2 = unlike_tweet(TWITTER_USER_ID, l["id"], oauth)
            if success2:
                print(f"  ✓ unliked (retry)")
                unliked_today += 1
                burst_count += 1
                flagged.remove(l)
                save_flagged(FLAGGED_JSON, flagged)
            else:
                print(f"  ❌  failed after retry: {reason2}")
                failed += 1

        else:
            print(f"❌  failed: {reason}")
            failed += 1

        time.sleep(random.uniform(JITTER_MIN, JITTER_MAX))

    elapsed = int(time.time() - session_start)
    remaining = len(load_flagged(FLAGGED_JSON))

    print(f"\n{'─'*60}")
    print(f"  Session complete ({elapsed//60}m {elapsed%60}s).")
    print(f"  {unliked_today} unliked  |  {already_gone} already gone  |  {failed} failed")
    print(f"  {remaining} likes still remaining in flagged_likes.json")
    if remaining > 0:
        print(f"  Approx. {remaining / DAILY_CAP:.1f} more day(s) to finish.")
    print(f"{'─'*60}")

    return unliked_today, already_gone, failed


def main():
    # ── Validate config ────────────────────────────────────────────────────
    placeholders = [
        TWITTER_API_KEY, TWITTER_API_SECRET,
        TWITTER_ACCESS_TOKEN, TWITTER_ACCESS_TOKEN_SECRET,
    ]
    if any("YOUR_" in p for p in placeholders):
        sys.exit("❌  Please fill in your X API credentials in the CONFIGURATION section.")
    if "YOUR_" in TWITTER_USER_ID:
        sys.exit("❌  Please fill in TWITTER_USER_ID in the CONFIGURATION section (find it in your archive's data/account.js).")

    # ── Load and review ────────────────────────────────────────────────────
    flagged = load_flagged(FLAGGED_JSON)

    if not flagged:
        print("\n✅  flagged_likes.json is empty — nothing to unlike.")
        return

    print(f"\n{'─'*60}")
    print(f"  unlike_nuke.py — auto-scheduled mode")
    print(f"  {len(flagged)} likes to remove.")
    print(f"  Daily limit: {DAILY_CAP}/day  |  Burst size: {BURST_SIZE}")
    print(f"  Resets at: {RESET_HOUR_UTC:02d}:{RESET_MINUTE_UTC:02d} UTC (3:30am PST) each day")
    print(f"  Estimated days to finish: {len(flagged) / DAILY_CAP:.1f}")
    print(f"{'─'*60}\n")

    for idx, l in enumerate(flagged, 1):
        display = l["text"].replace("\n", " ") if l["text"] else "[no text]"
        if len(display) > 120:
            display = display[:117] + "..."
        print(f"  [{idx:>3}]  {display}")

    print(f"\n{'─'*60}")
    print(f"  The script will run automatically each day until done.")
    print(f"  Leave this terminal open and don't let the computer sleep.")
    confirm = input("  Type  YES  to proceed, or anything else to cancel: ").strip()

    if confirm != "YES":
        print("\n🚫  Cancelled.")
        return

    # ── Set up OAuth ───────────────────────────────────────────────────────
    from requests_oauthlib import OAuth1Session

    oauth = OAuth1Session(
        TWITTER_API_KEY,
        client_secret=TWITTER_API_SECRET,
        resource_owner_key=TWITTER_ACCESS_TOKEN,
        resource_owner_secret=TWITTER_ACCESS_TOKEN_SECRET,
    )

    # ── Main loop ──────────────────────────────────────────────────────────
    day = 1
    while True:
        print(f"\n{'═'*60}")
        print(f"  🗓️   Day {day} — {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}")
        print(f"{'═'*60}\n")

        unliked, already_gone, failed = run_session(oauth)

        # Check if we're done
        remaining = load_flagged(FLAGGED_JSON)
        if not remaining:
            print(f"\n🎉  All done! flagged_likes.json is empty.")
            print(f"    Your Twitter likes have been cleaned up.\n")
            break

        # Wait until next reset
        wait_until_reset()
        day += 1


if __name__ == "__main__":
    main()
