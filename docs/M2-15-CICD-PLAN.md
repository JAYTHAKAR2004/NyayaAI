# NyayaAI — M2-15 CI/CD Plan (`.github/workflows/ci.yml`)

**Date:** 2027-01-01  
**File Created:** [.github/workflows/ci.yml](file:///D:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/.github/workflows/ci.yml) (unpushed draft — **CI checks ONLY; zero auto-deploy!**)

## 1. Backend CI Job (`backend-ci`, Python `3.12.6`)
1. `pip install -r requirements.txt` (includes `cryptography==51.0.1`).
2. `pip check` (dependency integrity).
3. `python -m compileall -q app tests`.
4. `pytest tests -q --ignore=tests/test_redis_live_integration.py` (offline suite).
   - *Follow-up enhancement:* Add a GitHub Actions `services: redis: image: redis:7.4-alpine` block to run `test_redis_live_integration.py` in CI too!
   - *Follow-up enhancement:* Add `pip-audit` job once owner approves installing it in CI.

## 2. Frontend CI Job (`frontend-ci`, Node `22`)
1. `npm ci` (clean install from `package-lock.json`).
2. `npm audit --omit=dev`.
3. `npx tsc --noEmit`.
4. Scoped `npx eslint --max-warnings=0` on M2-10–M2-14 files *(expand once unscoped `npm run lint` hang is profiled in Linux CI)*.
5. `NODE_ENV=production npm run build`.
   - *Follow-up enhancement:* Fix `frontend/tests/register-alias.mjs` so all `11` frontend test files (`51/51`) run natively in CI without the scratch loader.

## 3. Deployment Policy
- Auto-deployment to Render (`autoDeployTrigger: off`) and Vercel production promotions remain **disabled/manual** until owner approves branch protection rules, environment secrets, and release gates.
