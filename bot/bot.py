#!/usr/bin/env python3
"""
StakeCruncher Drop Claimer Bot
Automatically claims drops on stakecruncher.com every 60-80 minutes.
"""

import asyncio
import json
import logging
import os
import random
import sys
import time
from datetime import datetime
from pathlib import Path

import requests
from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeoutError
from playwright_stealth import Stealth

# ── Config ────────────────────────────────────────────────────────────────────
CAPTCHA_API_KEY     = os.environ.get("CAPTCHA_API_KEY", "")
DISCORD_WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL", "")
SEALIFY_API_BASE    = "https://sealify.xyz/api/v1"
TARGET_URL          = "https://stakecruncher.com"
COOKIES_FILE        = Path(__file__).parent / "cookies.json"
MIN_INTERVAL        = 60 * 60   # 60 minutes in seconds
MAX_INTERVAL        = 80 * 60   # 80 minutes in seconds

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("dropclaimer")


# ── Discord notifications ─────────────────────────────────────────────────────
def discord_notify(message: str, color: int = 0x00FF00) -> None:
    """Send an embed message to the configured Discord webhook."""
    if not DISCORD_WEBHOOK_URL:
        return
    try:
        payload = {
            "embeds": [{
                "title": "🎰 StakeCruncher Drop Bot",
                "description": message,
                "color": color,
                "timestamp": datetime.utcnow().isoformat(),
                "footer": {"text": "stakecruncher.com auto-claimer"},
            }]
        }
        r = requests.post(DISCORD_WEBHOOK_URL, json=payload, timeout=10)
        if r.status_code not in (200, 204):
            log.warning(f"Discord notify failed: {r.status_code} {r.text[:200]}")
    except Exception as exc:
        log.warning(f"Discord notify error: {exc}")


# ── Captcha solver (Sealify.xyz – exploratory attempt) ────────────────────────
def solve_hcaptcha(sitekey: str, page_url: str) -> "str | None":
    """
    Attempt to solve hCaptcha via Sealify.xyz (https://sealify.xyz/docs).
    Sealify is primarily a Discord joiner/booster service — this is an
    exploratory attempt to see if it returns a usable captcha token.

    POST /api/v1/task/create  → { task_id }
    GET  /api/v1/task/{id}    → { task: { status, captcha_token?, token?, ... } }
    """
    log.info(f"[CAPTCHA] Submitting Sealify task  sitekey={sitekey[:12]}…")
    try:
        resp = requests.post(
            f"{SEALIFY_API_BASE}/task/create",
            headers={
                "X-API-Key": CAPTCHA_API_KEY,
                "Content-Type": "application/json",
            },
            json={
                "task_type":   "join",
                "invite_code": sitekey,
                "tokens":      [],
                "solver_mode": "capsolver",
            },
            timeout=30,
        )
        log.info(f"[CAPTCHA] Sealify submit HTTP {resp.status_code}  body={resp.text[:300]!r}")
        if not resp.text.strip():
            log.error("[CAPTCHA] Empty response from Sealify – check CAPTCHA_API_KEY")
            return None
        data = resp.json()
    except Exception as exc:
        log.error(f"[CAPTCHA] Sealify submit error: {exc}")
        return None

    task_id = data.get("task_id")
    if not task_id:
        log.error(f"[CAPTCHA] No task_id from Sealify: {data}")
        return None

    log.info(f"[CAPTCHA] Polling Sealify  task_id={task_id}")
    # Poll up to ~60 seconds (20 × 3 s)
    for attempt in range(20):
        time.sleep(3)
        try:
            poll = requests.get(
                f"{SEALIFY_API_BASE}/task/{task_id}",
                headers={"X-API-Key": CAPTCHA_API_KEY},
                timeout=15,
            )
            pdata = poll.json()
            task  = pdata.get("task", {})
            status = task.get("status", "unknown")
            log.info(f"[CAPTCHA]   attempt {attempt + 1}/20 – status={status}")

            if status in ("completed", "stopped", "cancelled"):
                # Try every field that might carry a captcha token
                token = (
                    task.get("captcha_token")
                    or task.get("hcaptcha_token")
                    or task.get("token")
                    or task.get("solution", {}).get("gRecaptchaResponse")
                )
                if token:
                    log.info(f"[CAPTCHA] Sealify returned a token ✅")
                    return token
                log.warning(f"[CAPTCHA] Sealify task done but no captcha token: {task}")
                return None

            if status == "failed":
                log.error(f"[CAPTCHA] Sealify task failed: {task}")
                return None
        except Exception as exc:
            log.warning(f"[CAPTCHA]   poll error: {exc}")

    log.error("[CAPTCHA] Sealify polling timed out")
    return None


# ── Main claim session ────────────────────────────────────────────────────────
async def claim_drop() -> bool:
    log.info("═" * 60)
    log.info("Starting drop claim session")
    log.info("═" * 60)

    if not COOKIES_FILE.exists():
        log.error(f"cookies.json not found at {COOKIES_FILE}")
        log.error("Export your cookies from Cookie-Editor and save them as bot/cookies.json")
        discord_notify("⚠️ **cookies.json missing** – bot cannot authenticate.", color=0xFF0000)
        return False

    async with async_playwright() as pw:
        # Use the system Chromium (fully linked against Nix libs) instead of
        # Playwright's bundled headless-shell, which is missing shared libs on NixOS.
        SYSTEM_CHROMIUM = "/nix/store/qa9cnw4v5xkxyip6mb9kxqfq1z4x2dx1-chromium-138.0.7204.100/bin/chromium"
        browser = await pw.chromium.launch(
            executable_path=SYSTEM_CHROMIUM,
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
        )
        context = await browser.new_context(
            viewport={"width": 1280, "height": 720},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
        )

        try:
            # ── Load cookies ──────────────────────────────────────────────────
            with open(COOKIES_FILE) as f:
                raw_cookies = json.load(f)

            # Handle both export formats:
            # - Cookie-Editor "Export as JSON": plain list [{...}, ...]
            # - Cookie-Editor "Export" (default): {"url": "...", "cookies": [...]}
            if isinstance(raw_cookies, dict) and "cookies" in raw_cookies:
                raw_cookies = raw_cookies["cookies"]

            playwright_cookies = []
            for c in raw_cookies:
                # Skip strings, comments, or anything that isn't a cookie dict
                if not isinstance(c, dict):
                    continue
                if c.get("name", "").startswith("_comment") or not c.get("name"):
                    continue
                # Playwright requires sameSite in title-case (Strict|Lax|None);
                # Cookie-Editor exports lowercase ("lax"). Normalize here.
                same_site_raw = c.get("sameSite", "Lax") or "Lax"
                same_site = same_site_raw.capitalize()
                if same_site not in ("Strict", "Lax", "None"):
                    same_site = "Lax"
                cookie: dict = {
                    "name":     c.get("name", ""),
                    "value":    c.get("value", ""),
                    "domain":   c.get("domain", ".stakecruncher.com"),
                    "path":     c.get("path", "/"),
                    "secure":   bool(c.get("secure", False)),
                    "httpOnly": bool(c.get("httpOnly", False)),
                    "sameSite": same_site,
                }
                exp = c.get("expirationDate") or c.get("expires")
                if exp:
                    cookie["expires"] = float(exp)
                playwright_cookies.append(cookie)

            if not playwright_cookies:
                log.error("No valid cookies found in cookies.json – replace it with your Cookie-Editor export")
                discord_notify("⚠️ **cookies.json is empty or still has the placeholder** – paste your real Cookie-Editor export.", color=0xFF0000)
                return False

            await context.add_cookies(playwright_cookies)
            log.info(f"Loaded {len(playwright_cookies)} cookies")

            page = await context.new_page()

            # Apply stealth patches so hCaptcha's invisible mode doesn't flag
            # us as a headless bot and auto-passes the challenge.
            await Stealth().apply_stealth_async(page)

            # ── Navigate ──────────────────────────────────────────────────────
            log.info(f"Navigating to {TARGET_URL} …")
            await page.goto(TARGET_URL, wait_until="domcontentloaded", timeout=60_000)
            await asyncio.sleep(3)

            # ── Click "Claim your drop" ───────────────────────────────────────
            claim_selectors = [
                "button:has-text('Claim your drop')",
                "button:has-text('Claim Your Drop')",
                "button:has-text('claim your drop')",
                "[class*='drop'] button",
                "button[class*='claim']",
            ]
            claim_btn = None
            for sel in claim_selectors:
                try:
                    claim_btn = await page.wait_for_selector(sel, timeout=10_000)
                    if claim_btn:
                        break
                except Exception:
                    continue

            if not claim_btn:
                log.error("Could not locate 'Claim your drop' button")
                await page.screenshot(path="bot/debug_no_claim.png")
                discord_notify(
                    "⚠️ **Claim your drop** button not found.\n"
                    "Are you still logged in?  Check `bot/debug_no_claim.png`.",
                    color=0xFF9900,
                )
                return False

            outer_html = await claim_btn.evaluate("el => el.outerHTML")
            log.info(f"Claim button outerHTML: {outer_html}")

            log.info("Clicking 'Claim your drop' …")
            await claim_btn.click()
            await asyncio.sleep(2)

            # ── hCaptcha detection & solving ──────────────────────────────────
            captcha_present = False
            try:
                await page.wait_for_selector(
                    "iframe[src*='hcaptcha'], iframe[data-hcaptcha-widget-id]",
                    timeout=6_000,
                )
                captcha_present = True
            except Exception:
                # Check frames directly
                for frame in page.frames:
                    if "hcaptcha" in frame.url:
                        captcha_present = True
                        break

            if captcha_present:
                log.info("[CAPTCHA] hCaptcha detected (invisible)")
                discord_notify("🔐 hCaptcha detected – waiting for auto-resolve…", color=0xFFFF00)

                # ── Strategy 1: wait for native auto-complete ─────────────────
                # Invisible hCaptcha fires its callback automatically when the
                # browser passes signal checks.  Since we run with real session
                # cookies the challenge often resolves on its own within ~20 s.
                # We poll the hidden response field and all known callback slots.
                token: str | None = None
                log.info("[CAPTCHA] Waiting up to 30s for native auto-complete …")
                for _tick in range(30):
                    await asyncio.sleep(1)
                    token = await page.evaluate("""() => {
                        // Check the hidden response textarea hCaptcha populates
                        for (const sel of [
                            'textarea[name="h-captcha-response"]',
                            '[name="h-captcha-response"]',
                            'textarea[id*="hcaptcha"]',
                        ]) {
                            const el = document.querySelector(sel);
                            if (el && el.value && el.value.length > 20) return el.value;
                        }
                        // Some sites expose the token on window directly
                        if (window.__hcaptchaToken && window.__hcaptchaToken.length > 20)
                            return window.__hcaptchaToken;
                        return null;
                    }""")
                    if token:
                        log.info(f"[CAPTCHA] Native auto-complete token received after {_tick + 1}s ✅")
                        break

                # ── Strategy 2: DraxonSolver (fallback) ───────────────────────
                # Only reached if the browser couldn't auto-resolve.
                # NOTE: DraxonSolver loads the page without session cookies, so
                # the captcha widget may not render for their workers.  This
                # fallback is kept for completeness but may not work for sites
                # that require an authenticated session to show the challenge.
                if not token:
                    log.warning("[CAPTCHA] Native auto-complete timed out – trying DraxonSolver …")
                    import re as _re
                    from urllib.parse import urlparse, parse_qs as _parse_qs
                    sitekey: str | None = None

                    html_src = await page.content()
                    uuid_re = _re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', _re.I)
                    for candidate in uuid_re.findall(html_src):
                        if candidate.replace('-', '').replace('0', ''):
                            sitekey = candidate
                            break

                    if not sitekey:
                        sitekey = await page.evaluate("""() => {
                            const el = document.querySelector('[data-sitekey]');
                            if (el) return el.getAttribute('data-sitekey');
                            return null;
                        }""")

                    log.info(f"[CAPTCHA] sitekey: {sitekey}")
                    if sitekey:
                        token = solve_hcaptcha(sitekey, TARGET_URL)

                if not token:
                    log.error("[CAPTCHA] All solve strategies failed – aborting session")
                    discord_notify("❌ Captcha solve **failed** (native + DraxonSolver both timed out).", color=0xFF0000)
                    return False

                # ── Inject token ──────────────────────────────────────────────
                await page.evaluate("""(token) => {
                    const ta = document.querySelector(
                        'textarea[name="h-captcha-response"], [name="h-captcha-response"]'
                    );
                    if (ta) {
                        Object.getOwnPropertyDescriptor(
                            window.HTMLTextAreaElement.prototype, 'value'
                        ).set.call(ta, token);
                        ta.dispatchEvent(new Event('input',  { bubbles: true }));
                        ta.dispatchEvent(new Event('change', { bubbles: true }));
                    }
                    const callbacks = [
                        window.hcaptchaOnLoad,
                        window.onSuccessCallback,
                        window.__hcaptchaCallback,
                    ];
                    callbacks.forEach(cb => { try { if (cb) cb(token); } catch(e) {} });
                    document.dispatchEvent(
                        new CustomEvent('hcaptcha-solved', { detail: { token } })
                    );
                }""", token)
                log.info("[CAPTCHA] Token injected ✅")
                await asyncio.sleep(4)
            else:
                log.info("No hCaptcha detected – continuing")

            # ── Wait for multiplier animation ─────────────────────────────────
            # The site picks the multiplier automatically via animation.
            # We wait for it to settle before clicking Bank it!
            log.info("Waiting for multiplier animation to finish (10 s) …")
            await asyncio.sleep(10)

            # Log reward/multiplier element
            try:
                for sel in [
                    "[class*='multiplier']",
                    "[class*='reward']",
                    "[class*='prize']",
                    "[class*='win']",
                    "[class*='amount']",
                ]:
                    el = await page.query_selector(sel)
                    if el:
                        mult_html = await el.evaluate("el => el.outerHTML")
                        mult_text = await el.inner_text()
                        log.info(f"Reward multiplier outerHTML: {mult_html}")
                        log.info(f"Reward multiplier text: {mult_text.strip()}")
                        break
            except Exception:
                pass

            # ── Click "Bank it!" ──────────────────────────────────────────────
            bank_selectors = [
                "button:has-text('Bank it!')",
                "button:has-text('Bank It!')",
                "button:has-text('Bank it')",
                "button:has-text('BANK IT')",
                "button:has-text('0.01')",
                "[class*='bank'] button",
                "button[class*='bank']",
            ]
            bank_btn = None
            for sel in bank_selectors:
                try:
                    bank_btn = await page.wait_for_selector(sel, timeout=15_000)
                    if bank_btn:
                        break
                except Exception:
                    continue

            if not bank_btn:
                log.error("Could not locate 'Bank it!' button")
                await page.screenshot(path="bot/debug_no_bank.png")
                discord_notify(
                    "⚠️ **Bank it!** button not found.\nCheck `bot/debug_no_bank.png`.",
                    color=0xFF9900,
                )
                return False

            bank_html = await bank_btn.evaluate("el => el.outerHTML")
            log.info(f"Bank it button outerHTML: {bank_html}")

            log.info("Clicking 'Bank it!' …")
            await bank_btn.click()
            await asyncio.sleep(4)

            # ── Extract final reward ──────────────────────────────────────────
            reward_text = "?"
            reward_html = ""
            for sel in [
                "[class*='reward']",
                "[class*='amount']",
                "[class*='prize']",
                "[class*='win']",
                "[class*='payout']",
            ]:
                try:
                    el = await page.query_selector(sel)
                    if el:
                        reward_text = (await el.inner_text()).strip()
                        reward_html = await el.evaluate("el => el.outerHTML")
                        log.info(f"Reward element outerHTML: {reward_html}")
                        break
                except Exception:
                    pass

            log.info(f"✅  Drop claimed!  Reward: {reward_text}")
            discord_notify(
                f"✅ **Drop claimed!**\n"
                f"💰 Reward: `{reward_text}`\n"
                f"🕐 `{datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC`",
                color=0x00FF00,
            )
            return True

        except PlaywrightTimeoutError as exc:
            log.error(f"Playwright timeout: {exc}")
            discord_notify(f"❌ Timeout error:\n```{exc}```", color=0xFF0000)
            return False
        except Exception as exc:
            log.error(f"Unexpected error: {exc}", exc_info=True)
            discord_notify(f"❌ Unexpected error:\n```{exc}```", color=0xFF0000)
            return False
        finally:
            await context.close()
            await browser.close()
            log.info("Browser closed")


# ── Entry point ───────────────────────────────────────────────────────────────
async def main() -> None:
    # Validate config
    if not CAPTCHA_API_KEY:
        log.error("CAPTCHA_API_KEY environment variable is not set.")
        sys.exit(1)

    if not DISCORD_WEBHOOK_URL:
        log.warning("DISCORD_WEBHOOK_URL not set – Discord notifications are disabled")

    log.info("╔══════════════════════════════════════════════╗")
    log.info("║   StakeCruncher Drop Claimer  v1.0           ║")
    log.info("╚══════════════════════════════════════════════╝")
    log.info(f"  Interval : {MIN_INTERVAL//60}–{MAX_INTERVAL//60} minutes (random)")
    log.info(f"  Captcha  : captcha.draxon.one")
    log.info(f"  Cookies  : {COOKIES_FILE}")
    log.info(f"  Discord  : {'enabled' if DISCORD_WEBHOOK_URL else 'disabled'}")

    discord_notify(
        "🚀 **Bot started!**\n"
        f"Running drop claimer loop every **{MIN_INTERVAL//60}–{MAX_INTERVAL//60} minutes**.",
        color=0x0099FF,
    )

    session = 0
    while True:
        session += 1
        log.info(f"── Session #{session} ──────────────────────────────────")
        success = await claim_drop()

        interval = random.randint(MIN_INTERVAL, MAX_INTERVAL)
        mins, secs = divmod(interval, 60)
        log.info(f"Session #{session} done  (success={success})")
        log.info(f"Next run in {mins}m {secs}s …")
        discord_notify(
            f"⏰ Session **#{session}** complete.\nNext claim in **{mins} min {secs} sec**.",
            color=0x0099FF if success else 0xFF9900,
        )
        await asyncio.sleep(interval)


if __name__ == "__main__":
    asyncio.run(main())
