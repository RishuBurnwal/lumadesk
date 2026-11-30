# Lumadesk 0.2.3 — ngrok setup via main.py (Hinglish)

## Aap ne jo maanga

`main.py` ke through ngrok install ho, token maange, token set kare, phir sab settings check ho.

## Kya kiya

1. **Install ab winget ke bina bhi hota hai.** Setup pehle `winget install Ngrok.Ngrok` try karta
   hai. Agar winget nahi hai ya fail ho jaye, Lumadesk official ngrok zip (ya cloudflared exe)
   download karke `<data dir>\bin` me rakhta hai aur wahi binary use karta hai. Verify aur tunnel
   start dono PATH ke bajaye is managed binary ko bhi dhoondte hain.
2. **Token setup me hi.** Complete setup me ngrok chunne ke baad authtoken poochha jaata hai
   (hidden input on a real console), `tunnels.json` me save hota hai aur
   `ngrok config add-authtoken` chalta hai. Token kabhi print/log nahi hota.
3. **Live check.** Is machine par ngrok pehle se PATH par tha, phir bhi fallback download alag se
   test kiya: official binary (33 MB) download hua aur `ngrok version` -> 3.39.13 chala.
4. **Poora setup audit.** Complete setup + menu 4 verify:
   - python dependencies: ok
   - project venv: ok
   - tunnel ngrok: ready (token mask `ngro...KnHX`)
   - cloudflared: not installed (optional; install from menu 4 or setup)
   - data dir `C:\Users\rishu\.lumadesk` (tunnels.json me token, active = ngrok)
5. **Real tunnel.** Menu 1 se server chala: `https://fretful-ranging-putdown.ngrok-free.dev`
   public URL bana, `/healthz` -> 200 `{"ok":true}`, `/login` -> 200. App band karne par ngrok
   child bhi band hua.

## Naya evidence

- `memory/evidence/ngrok-setup.txt` — 7/7 PASS (token saved, verify ready, token never printed,
  banner URL, public healthz/login 200, child stopped).
- `memory/evidence/publish-v023.txt` — release record.

## Notes

- ngrok ka naya free domain `.ngrok-free.dev` hota hai; app API se URL leta hai, isliye naam se
  farak nahi padta.
- Token repo me kahin nahi hai (grep se check kiya); sirf `C:\Users\rishu\.lumadesk\tunnels.json`
  aur ngrok ke global config me hai.
- cloudflared optional hai. Chahiye to menu 2/4 se install kar lo — wahi fallback use hoga.

## Release

https://github.com/RishuBurnwal/lumadesk/releases/tag/v0.2.3 (latest)