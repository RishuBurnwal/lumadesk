# Needs user / blocked / MANUAL-PENDING

## MANUAL-PENDING

### M1 — T08 ngrok real tunnel
ngrok is installed (3.39.13) but has no account credential: real start fails with ERR_NGROK_4018.
Steps for you:
1. Create a free account at https://dashboard.ngrok.com/signup and copy the authtoken.
2. Run: `ngrok config add-authtoken <TOKEN>`  (token is stored in the user profile, not the repo).
3. Later, when Lumadesk runs with `--tunnel ngrok`, the banner should print an https URL.

### M2 — T08 cloudflared real tunnel
cloudflared is not installed. Steps for you:
1. Install: `winget install Cloudflare.cloudflared` (or download from Cloudflare).
2. Run Lumadesk with `--tunnel cloudflared`; banner should print an https://*.trycloudflare.com URL.
