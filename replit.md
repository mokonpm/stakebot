# StakeCruncher Drop Claimer

Automated bot that claims the daily drop on stakecruncher.com every 60–80 minutes, attempts hCaptcha solving via Sealify.xyz, banks the reward, and notifies Discord.

## Run & Operate

- **Start the bot** → use the **"Drop Claimer Bot"** workflow in the Run panel, or:
  `cd bot && python3 bot.py`
- `pnpm --filter @workspace/api-server run dev` — run the API server (port 5000)
- `pnpm run typecheck` — full typecheck across all packages
- `pnpm run build` — typecheck + build all packages
- `pnpm --filter @workspace/api-spec run codegen` — regenerate API hooks and Zod schemas from the OpenAPI spec
- `pnpm --filter @workspace/db run push` — push DB schema changes (dev only)
- Required env: `DATABASE_URL` — Postgres connection string

## Stack

- pnpm workspaces, Node.js 24, TypeScript 5.9
- API: Express 5
- DB: PostgreSQL + Drizzle ORM
- Validation: Zod (`zod/v4`), `drizzle-zod`
- API codegen: Orval (from OpenAPI spec)
- Build: esbuild (CJS bundle)

## Where things live

_Populate as you build — short repo map plus pointers to the source-of-truth file for DB schema, API contracts, theme files, etc._

## Architecture decisions

_Populate as you build — non-obvious choices a reader couldn't infer from the code (3-5 bullets)._

## Product

Python bot (`bot/bot.py`) that:
1. Loads cookies from `bot/cookies.json` and opens stakecruncher.com in headless Chrome
2. Clicks "Claim your drop", solves any hCaptcha via captcha.draxon.one API
3. Waits for the multiplier animation, clicks "Bank it!"
4. Sends a Discord embed notification with the reward amount
5. Sleeps a random 60–80 min interval and repeats indefinitely

## User preferences

- Captcha solving service: Sealify.xyz (`SEALIFY_API_BASE = https://sealify.xyz/api/v1`)
- Multiplier strategy: highest available (auto-selected by site animation)
- Discord notifications: webhook only

## Gotchas

_Populate as you build — sharp edges, "always run X before Y" rules._

## Pointers

- See the `pnpm-workspace` skill for workspace structure, TypeScript setup, and package details
