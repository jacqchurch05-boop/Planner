# Deploy Jackie's Planner to Render

This project is already prepared for deployment.

## What is already set up
- `server(1).py` supports `HOST` and `PORT` env vars.
- `Procfile` is present with `web: python server.py`.
- `render.yaml` is present for Render Blueprint deploys.
- `requirements.txt` is present (no third-party packages required).

## 1) Put this folder on GitHub
1. Go to https://github.com and create a new repository.
2. Upload all files from this folder into that repo.

## 2) Deploy on Render
1. Go to https://render.com and sign in.
2. Click `New +` -> `Blueprint`.
3. Connect your GitHub account and pick your planner repo.
4. Confirm the service from `render.yaml` and click `Apply`.
5. Wait for deploy to finish.

## 3) Open your live app
- Render will give you a public URL like:
  - `https://jackies-planner.onrender.com`

## 4) Verify health
- Open:
  - `https://YOUR-RENDER-URL/api/health`
- Expected JSON includes `"ok": true`.

## If deploy fails
- Open Render logs and make sure start command is:
  - `python server.py`
- Ensure `PYTHON_VERSION` env var is `3.13.0` (or `3.12.x` if needed).
