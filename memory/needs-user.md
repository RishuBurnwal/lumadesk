# Needs user / blocked / MANUAL-PENDING

## MANUAL-PENDING

### M1 — T08 ngrok real tunnel
ngrok is installed (3.39.13) but has no account credential: real start fails with ERR_NGROK_4018.
Steps for you:
1. Create a free account at https://dashboard.ngrok.com/signup and copy the authtoken.
2. Run: `ngrok config add-authtoken <TOKEN>`  (token is stored in the user profile, not the repo).
3. Later, when Lumadesk runs with menu option 4 set to ngrok, the banner should print an https URL.

### M2 — T08 cloudflared real tunnel
cloudflared is not installed. Steps for you:
1. Install: `winget install Cloudflare.cloudflared` (or download from Cloudflare).
2. Run Lumadesk with menu option 4 set to cloudflared; banner should print an https://*.trycloudflare.com URL.

### M3 — T13 second-device login proof
Login/logout is proven over real HTTP on localhost and in a real browser (memory/evidence/T13.txt,
t27-recheck.txt). A phone/other PC on the LAN is not available to the agent. Steps for you:
1. Start Lumadesk on the host PC.
2. On another device open the "Network" URL from the banner, sign in, confirm the viewer page, then
   sign out and confirm you land back on /login.

### M5 — T21 terminal on a real host console
The terminal round-trip and process-tree kill are proven (memory/evidence/terminal-audit.txt) with a
direct WebSocket client. Opening the terminal from the browser console after ticking `shell_enabled`
and granting `can_shell` is worth one manual click-through on your machine.
