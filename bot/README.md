# StakeCruncher Drop Claimer Bot

Automatically claims your drop on [stakecruncher.com](https://stakecruncher.com) every **60–80 minutes** at random.

## What it does

1. Opens stakecruncher.com in a headless Chrome browser
2. Loads your session cookies so it's logged in as you
3. Clicks **"Claim your drop"**
4. If an hCaptcha appears, solves it automatically via **captcha.draxon.one**
5. Waits for the multiplier animation to finish
6. Clicks **"Bank it!"**
7. Sends a Discord notification with the result
8. Closes the browser and waits 60–80 min before repeating

All actions (button outerHTML, sitekey, reward, errors) are printed to the terminal.

---

## Setup

### 1. Export your cookies

1. Log in to [stakecruncher.com](https://stakecruncher.com) in your browser.
2. Install the **Cookie-Editor** extension ([Chrome](https://chrome.google.com/webstore/detail/cookie-editor/hlkenndednhfkekhgcdicdfddnkalmdm) / [Firefox](https://addons.mozilla.org/en-US/firefox/addon/cookie-editor/)).
3. Open Cookie-Editor → click **Export** → copy the JSON.
4. Paste it into `bot/cookies.json` (replace the whole file contents).

### 2. Set your secrets (already done via Replit)

| Secret | Value |
|---|---|
| `CAPTCHA_API_KEY` | Your API key from [captcha.draxon.one](https://captcha.draxon.one/dashboard) |
| `DISCORD_WEBHOOK_URL` | Your Discord webhook URL |

### 3. Run the bot

```bash
cd bot
python3 bot.py
```

---

## Logs example

```
2024-07-18 14:00:00  INFO     ── Session #1 ──
2024-07-18 14:00:01  INFO     Loaded 12 cookies
2024-07-18 14:00:04  INFO     Navigating to https://stakecruncher.com …
2024-07-18 14:00:09  INFO     Claim button outerHTML: <button class="...">Claim your drop</button>
2024-07-18 14:00:10  INFO     Clicking 'Claim your drop' …
2024-07-18 14:00:11  INFO     [CAPTCHA] hCaptcha detected
2024-07-18 14:00:11  INFO     [CAPTCHA] Submitting hCaptcha task  sitekey=a5f74b19…
2024-07-18 14:00:38  INFO     [CAPTCHA] Solved after 27s
2024-07-18 14:00:42  INFO     [CAPTCHA] Token injected successfully
2024-07-18 14:00:52  INFO     Reward multiplier outerHTML: <span class="...">+$0.01</span>
2024-07-18 14:00:52  INFO     Bank it button outerHTML: <button ...>0.01</button>
2024-07-18 14:00:52  INFO     Clicking 'Bank it!' …
2024-07-18 14:00:56  INFO     ✅  Drop claimed!  Reward: +$0.01
2024-07-18 14:00:56  INFO     Next run in 71m 23s …
```

---

## Discord notifications

The bot sends an embed to your webhook for:
- 🚀 Bot started
- 🔐 Captcha detected
- ✅ Drop claimed (with reward amount)
- ⚠️ / ❌ Any errors

---

## Files

| File | Purpose |
|---|---|
| `bot.py` | Main bot script |
| `cookies.json` | Your stakecruncher.com session cookies |
| `debug_no_claim.png` | Screenshot saved if the claim button isn't found |
| `debug_no_bank.png` | Screenshot saved if the bank button isn't found |
