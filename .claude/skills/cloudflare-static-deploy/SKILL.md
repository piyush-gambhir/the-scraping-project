---
name: cloudflare-static-deploy
description: Safe manual deployment workflow for the 4 static Cloudflare Worker sites (document-ocr, image-everything, pdf-everything, scraping-everything)
---

# Cloudflare Static Site Deploy

1. **Confirm scope:** Only these static packages are hosted on Cloudflare (`projects.piyushgambhir.com`):
   - `document-ocr/web` -> `/document-ocr`
   - `image-everything/web` -> `/image-everything`
   - `pdf-everything/web` -> `/pdf-everything`
   - `pdf-everything/console` -> `/pdf-everything/console` (`NEXT_PUBLIC_BASE_PATH=/pdf-everything/console`, staged at `.cloudflare/assets/pdf-everything/console`)
   - `scraping-everything/apps/web` -> `/scraping-everything`
   - **No APIs are hosted** (`backend/` and `apps/api/` must NOT be deployed).
   - **Do NOT touch other workers** on `projects.piyushgambhir.com`.
2. **Manual deploy only:** Merging to `main` does NOT update these sites.
3. **Resolve the right account ID:** Run `wrangler whoami` and select the `piyushgambhir` account (multiple accounts exist for other businesses).
4. **Deploy with `pnpm run deploy`:** Always include `run` — bare `pnpm deploy` is a different built-in command:
   ```bash
   cd <web-package-dir>
   CLOUDFLARE_ACCOUNT_ID=<piyushgambhir-id> pnpm run deploy
   ```
   Or run `scripts/cf-deploy.sh <web-package-dir>`.
