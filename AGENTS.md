# Agent Guidance — `scraping-everything`

## Branch, Hosting & Deploy

- Default branch: `main`.
- Hosting: **static Cloudflare Worker only** at `projects.piyushgambhir.com/scraping-everything` (**no API is hosted**; do not deploy `apps/api/`).
- Merging to `main` does **NOT** auto-deploy; deploys are manual.
- To deploy, run from `apps/web/`:
  ```bash
  CLOUDFLARE_ACCOUNT_ID=<piyushgambhir-account-id> pnpm run deploy
  ```
  - Always include **`run`** (`pnpm run deploy`, NOT `pnpm deploy`, which is pnpm's built-in packaging command).
  - Run `wrangler whoami` and pick the `piyushgambhir` account (multiple accounts exist for other businesses).
- **Shared hub safety:** Other workers on `projects.piyushgambhir.com` outside `apps/web/wrangler.jsonc` belong to separate projects — **never delete or modify them**.

## Git, Assets & Python Helpers

- **Public PNG assets vs `.gitignore`:** Root `.gitignore` ignores `*.png` to keep temp screenshots untracked. To track public assets without deleting `*.png`, add scoped negations (e.g. `!apps/web/public/**` or `!apps/web/public/*.png`).
- **Python scripts:** Prefer stdlib (e.g. `struct` + `zlib` for PNG headers) instead of `PIL`/`Pillow` when running helper checks under system `python3`.
- **Git & SSH signing:** Never bypass signing or hooks (`--no-gpg-sign`, `--no-verify`, `commit.gpgsign=false`). If SSH signing fails (`No private key found`), tell the user to run `SSH_AUTH_SOCK=/run/user/$(id -u)/openssh_agent ssh-add`.
