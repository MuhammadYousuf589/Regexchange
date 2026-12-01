# Deploy regex-change online (Render, one click)

Local use does not change: `run.bat` still runs only on your own computer.
This page is only for putting a public demo online (for example to send a live link).

## One-click deploy
1. Make sure this project is pushed to GitHub (`git push`).
2. Click this button (or open the link) and sign in to Render with GitHub:

   [![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/MuhammadYousuf589/Regexchange)

   Link: https://render.com/deploy?repo=https://github.com/MuhammadYousuf589/Regexchange
3. Render reads `render.yaml` and shows one service called **regexchange** (free plan).
   Press **Deploy Blueprint** / **Apply**. Nothing else needs to be typed.
4. Wait for the build (a few minutes). The live link is shown at the top of the service page,
   for example `https://regexchange.onrender.com` (Render may add letters if the name is taken).
   Send that link to your teacher.

If the repository is private, Render asks for permission to read it. That is normal.

## What happens on Render
- Build: `pip install .`. Start: `python -m regex_change serve --public` (Python 3.12.8).
- `--public` listens on `0.0.0.0` on the port Render gives (`PORT`) and accepts requests only for
  the service's own address (`RENDER_EXTERNAL_HOSTNAME`, set by Render automatically).
  Other host names still get 400; cross-site browser requests still get 403.
- To use a custom domain, set `REGEX_CHANGE_PUBLIC_HOSTS` (comma-separated names, no `https://`).

## Things to know
- Free Render services sleep after about 15 minutes without visitors. The first visit after that
  takes about 30-60 seconds to wake up. Open the link once before showing it.
- One comparison runs at a time (same as local). If two people press Compare at the same moment,
  one sees "busy, try again" (HTTP 429).
- Vercel does not fit this app: it needs a normal always-running Python server that can start a
  worker process per request.
