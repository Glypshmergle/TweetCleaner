# twitter-cleanup

A Python pipeline for bulk-deleting tweets and unliking tweets from your Twitter/X account, using Claude AI to classify content and the X API v2 for deletion.

Built for the case where you want to clean up years of old tweets and likes based on content criteria — in this case, identifying and removing politically sensitive content using an LLM classifier rather than naive keyword matching.

---

## How it works

1. **Export your Twitter archive** from Twitter/X settings. This gives you a local snapshot of all your tweets and likes, including full text, without requiring any API read calls.
2. **Sweep scripts** read your local archive, send tweets/likes to Claude in batches for classification, and save flagged content to JSON files.
3. **Delete/unlike scripts** read those JSON files and call the X API to remove the flagged content, with rate limit handling and resumability built in.

The pipeline is designed to be run in multiple passes — each sweep only processes previously unseen content, so you can run it multiple times to catch anything missed due to LLM variance.

---

## Project structure

```
twitter-cleanup/
│
├── tweets/
│   ├── sweep_tweets.py          # Classify tweets from archive, save flagged to JSON
│   ├── build_unflagged.py       # One-time utility: build unflagged_tweets.json
│   ├── secondary_sweep.py       # Re-examine unflagged tweets for additional passes
│   └── delete_tweets.py         # Delete flagged tweets via X API v2
│
├── likes/
│   ├── sweep_likes.py           # Classify likes from archive, save flagged to JSON
│   ├── build_unflagged_likes.py # One-time utility: build unflagged_likes.json
│   ├── secondary_sweep_likes.py # Re-examine unflagged likes for additional passes
│   └── unlike_nuke.py           # Unlike flagged likes via X API v2 (auto-scheduled)
│
└── README.md
```

---

## Prerequisites

- Python 3.10+
- A Twitter/X archive (request from Settings → Your Account → Download an archive)
- An [Anthropic API key](https://console.anthropic.com) with credits
- A [Twitter/X Developer account](https://developer.twitter.com) with an app configured for OAuth 1.0a with Read and Write permissions

### Install dependencies

```bash
pip install anthropic requests requests-oauthlib
```

---

## Setup

### 1. Twitter/X Developer credentials

In the [X Developer Portal](https://developer.x.com):
- Create an app (or use an existing one)
- Enable OAuth 1.0a with **Read and Write** permissions
- Generate your Access Token and Access Token Secret
- Note down all four credentials:
  - Consumer Key
  - Consumer Secret
  - Access Token
  - Access Token Secret

### 2. Fill in credentials

Each script has a `CONFIGURATION` section at the top. Fill in:
- Your Anthropic API key (sweep scripts only)
- Your four X API credentials (delete/unlike scripts only)
- The path to your archive file (`tweets.js` or `like.js`)

Your Twitter user ID (needed for `unlike_nuke.py`) can be found in your archive at `data/account.js`.

---

## Usage

### Tweets

**Step 1 — First sweep**
```bash
python sweep_tweets.py
```
Reads `tweets.js`, classifies all tweets with Claude, saves flagged tweets to `flagged_tweets.json` and all processed IDs to `processed_ids.json`.

**Step 2 — Build unflagged list**
```bash
python build_unflagged.py
```
Run once after the first sweep. Creates `unflagged_tweets.json` from everything not flagged.

**Step 3 — Additional sweeps (optional)**
```bash
python secondary_sweep.py
```
Re-examines `unflagged_tweets.json` to catch anything missed. Run multiple times until newly flagged count converges to near zero.

**Step 4 — Delete**
```bash
python delete_tweets.py
```
Deletes all flagged tweets via the X API. Saves progress after each deletion — safe to interrupt and resume. Rate limited to 50 deletions per 15 minutes.

---

### Likes

Same pattern as tweets:

```bash
python sweep_likes.py
python build_unflagged_likes.py
python secondary_sweep_likes.py  # repeat until convergence
python unlike_nuke.py
```

`unlike_nuke.py` includes a built-in scheduler — it runs in bursts of 45 unlikes, pauses between bursts for the rate limit window to reset, stops at 950 unlikes/day (X's daily cap), and automatically resumes the next day at a configured reset time. Just run it once and leave it.

---

## Rate limits

| Action | 15-min limit | Daily limit |
|---|---|---|
| Delete tweet | 50 | No known cap |
| Unlike tweet | 50 | ~1,000 |

The unlike scripts handle both limits automatically. At 1,000 unlikes/day, a library of 3,500 likes takes approximately 4 days to clear.

---

## Cost

Both Anthropic and X API usage incur costs:

- **Classification (Anthropic):** roughly $0.001–0.002 per tweet/like classified using Claude Sonnet. A full archive of ~7,000 items costs under $5.
- **Deletion/unliking (X API):** approximately $0.005–0.01 per action on the pay-per-use tier.

---

## Data files (not committed)

The following files are generated at runtime and excluded from the repo:

| File | Description |
|---|---|
| `flagged_tweets.json` | Tweets flagged for deletion |
| `unflagged_tweets.json` | Tweets not yet flagged |
| `processed_ids.json` | All tweet IDs already classified |
| `flagged_likes.json` | Likes flagged for unliking |
| `unflagged_likes.json` | Likes not yet flagged |
| `processed_like_ids.json` | All like IDs already classified |

---

## Notes

- The archive is read-only and never modified by any script.
- All delete/unlike operations save progress incrementally — interrupting and restarting is always safe.
- LLM classification has natural variance. Running multiple sweep passes and using a permissive prompt ("when in doubt, flag it") helps catch borderline content across runs.
- Textless retweets (`RT @user: https://t.co/...`) are automatically flagged since their content cannot be evaluated from the archive alone.
