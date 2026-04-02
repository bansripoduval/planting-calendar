# How to Deploy Your Planting Calendar App (Free)

This guide gets your app live on the internet with a public URL anyone can visit.
We'll use **Render** (free tier, no credit card needed).

---

## What's in this folder

- `flask_app.py` — the Python server (serves the app, proxies NOAA calls, sends WhatsApp reminders)
- `planting-reminder-app.html` — the full app UI (just zipcode + phone number)
- `requirements.txt` — Python dependencies (Flask + Gunicorn)
- `render.yaml` — tells Render how to run your app

---

## Step 1: Create a GitHub account (2 minutes)

1. Go to [github.com](https://github.com) and click **Sign up**
2. Pick a username, enter your email, set a password
3. Verify your email — done!

## Step 2: Create a new repository

1. Click the **+** button (top right) → **New repository**
2. Name it something like `planting-calendar`
3. Set it to **Public**
4. Check **"Add a README file"**
5. Click **Create repository**

## Step 3: Upload your files

1. On your new repo page, click **Add file** → **Upload files**
2. Drag in all 4 files from this `deploy` folder:
   - `flask_app.py`
   - `planting-reminder-app.html`
   - `requirements.txt`
   - `render.yaml`
3. Click **Commit changes**

## Step 4: Deploy on Render

1. Go to [render.com](https://render.com) and sign up with your GitHub account
2. Click **New** → **Web Service**
3. Connect your `planting-calendar` GitHub repo
4. Render will auto-detect the settings from `render.yaml`. If not:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn flask_app:app`
5. Select the **Free** plan

### Add your secret environment variables

Before clicking deploy, scroll down to the **Environment Variables** section and add these three:

| Key            | Value                                         |
|----------------|-----------------------------------------------|
| `NOAA_TOKEN`   | Your NOAA CDO API token                       |
| `TWILIO_SID`   | Your Twilio Account SID (starts with `AC...`) |
| `TWILIO_TOKEN` | Your Twilio Auth Token                        |
| `TWILIO_FROM`  | Your Twilio WhatsApp number (e.g. `+1...`)    |

These are stored securely on Render's servers — they're never visible in your code or to users. You can find your Twilio credentials at [console.twilio.com](https://console.twilio.com).

6. Click **Deploy Web Service**

## Step 5: You're live!

After a minute or two, Render gives you a URL like:

    https://planting-calendar-xxxx.onrender.com

Share this link with anyone — they enter their zipcode, see their planting calendar, type their phone number, and get WhatsApp reminders. That's it!

---

## Important: Twilio Sandbox Limitation

With the Twilio sandbox, users must first send **"join <your-sandbox-keyword>"** to the WhatsApp number (+14155238886) before they can receive messages. This is a Twilio sandbox requirement.

To remove this limitation, upgrade to a full Twilio WhatsApp Business account (Twilio guides you through the process in their console).

---

## Notes

- **Free tier spin-down:** Render's free tier sleeps your app after 15 minutes of inactivity. The first visit after sleep takes ~30 seconds to wake up. Totally fine for sharing with friends.
- **Custom domain:** You can add a custom domain later in Render's settings if you want.
- **Updates:** To update the app, just upload new files to GitHub. Render auto-redeploys.
- **Security:** Your Twilio credentials are stored as environment variables on Render, never in the source code that's visible on GitHub.
