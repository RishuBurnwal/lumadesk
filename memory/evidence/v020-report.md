# Lumadesk 0.2.0 — Hinglish report (tree menu, names, clean publish)

## Kya bana (naya)

1. **Tree menu** — `python main.py` par ab:
   `1) server start`, `2) complete setup`, `3) repo se update`, `4) tunnel settings`,
   `5) network/data settings`, `6) version`, `0) exit`. `4` aur `5` ke andar apne sub-menu hain
   (e.g. `4 → 1` = ngrok ka apna screen: token / install / on-off / verify).
2. **Complete setup** — venv banata hai, `requirements.txt` install karta hai, puchhta hai kaunsa
   tunnel chahiye (skip / ngrok / cloudflared), aapki permission par `winget` se install karta hai,
   ngrok token maang kar `ngrok config add-authtoken` bhi chala deta hai, phir sab verify karke
   menu dobara khol deta hai. Naye checkout me venv na ho to yeh setup bina kisi third-party
   module import kiye chalta hai (fresh install test isi ka proof hai).
3. **Repo update (option 3)** — GitHub archive download karke **har product file ka SHA256**
   local se compare karta hai, naya/badla hua list dikhata hai, `y/N` puchhta hai, aur sirf manzoor
   files likhta hai. `tests/`, `memory/`, data dir, `.venv` chhoote hi nahi. LF/CRLF farq ignore
   hota hai, is liye Windows checkout par jhooti "changed" list nahi aati.
4. **Tunnel settings (option 4)** — per-provider screen: token set/update (masked dikhta hai),
   install, enable/disable, verify; plus default tunnel choice (auto/ngrok/cloudflared/none) aur
   "verify every tunnel". Start se pehle hamesha verify hota hai: ek hi tunnel installed ho to wahi
   default, kai hon to puchhta hai, aur binary/token fail hone par public URL ke bina LAN par start
   karta hai aur wajah print karta hai.
5. **Client display name + multi-viewer** — login page par naam (default `client`, printable,
   max 40). Admin session table aur live presence me naam dikhta hai, chat me naam + account dono
   jaate hain. `max_viewers` tak kai named clients, har ek ka apna WebRTC peer.
6. **Special keys** — Alt+Tab, Ctrl+Shift+Esc, Win, Esc ke saath ab Tab, Enter, arrows, Delete,
   Ctrl+C/V/Z/A, F11. Combos me single character (jaise `c` for Ctrl+C) allowed hai.

## Verification (sab live, evidence ke saath)

| Kya | Result | Evidence |
| --- | --- | --- |
| Fresh install (system Python, koi venv nahi) | PASS — venv bana, deps install, verify all present, menu relaunch | `memory/evidence/fresh-install.txt` |
| Menu se fresh server start (temp data dir) | PASS — public+admin healthz 200, admin bana, `tunnels.json`/`secret.key` data dir me | `fresh-install.txt`, start log |
| Repo update (asli GitHub, `feat/initial-release`) | PASS — 1 changed (README), 44 unchanged, edit restore, koi `.update-tmp` nahi | `memory/evidence/update-e2e.txt` |
| Tunnel settings (token, mask, on/off, verify, default) | PASS — token save + `2ver...7890` mask, on/off, cloudflared "not installed", default=ngrok; `tunnels.json` sahi | `memory/evidence/tunnel-settings.txt` |
| Do viewers ke naam (Ravi, Sita) + admin table + presence | PASS | `memory/evidence/e2e-v020.txt` |
| Chat dono taraf, naam ke saath | PASS | same |
| Special keys (Esc, Tab) — koi rejection nahi | PASS | same |
| Terminal: PowerShell command | PASS (`Write-Output ((2+2)*11)` → `44`) | same |
| Terminal: CMD command | PASS (`echo cmd-ok-%OS%` → `cmd-ok-Windows_NT`) | same |
| Unit + lint | PASS — ruff clean, 262 tests pass | dev run output |

## Publish (clean)

- `main` branch ab **product-only**: 47 files — `main.py`, `lumadesk/`, `web/`, `docs/`,
  requirements/pyproject, LICENSE aur community docs. **Koi tests, memory, CI, data dir, db,
  key ya credentials nahi.**
- Tag `v0.2.0` push ho gaya; default branch `main`.
- Poora development tree (tests + CI + evidence) `feat/initial-release` branch par hai.
- Record: `memory/evidence/publish-v020.txt`.

## Ab bhi pending (aapke liye)

1. **Asli tunnel token** — ngrok ka apna authtoken daal kar `4 → 1 → 1` se save karein; phir
   `4 → 4` verify "ready" dikhayega aur start par public URL milega. (Verification me dummy token
   use hua tha aur wo global ngrok config se hata diya gaya hai.)
2. **cloudflared** install karna ho to `4 → 2 → 2` (winget) chala dein; abhi ye is machine par
   installed nahi hai.
3. Update check ke liye internet chahiye; CDN ki wajah se push ke turant baad kabhi purani archive
   mil sakti hai (20–30s baad sahi).

## Limits / risks

- Terminal ek hi pane per session; full-screen TUI xterm.js emulation par depend karta hai.
- Update sirf product paths chhoota hai (tests/memory/CI jaan-bujhkar skip) — is liye dev branch
  aur release alag rakhe gaye hain.
- Tunnel sirf tab kaam karega jab binary + token dono verify pass karein.
