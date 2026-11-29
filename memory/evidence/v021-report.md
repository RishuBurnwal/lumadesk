# Lumadesk 0.2.1 — mobile input fix (Hinglish)

## Problem jo aapne bataya

- Android se click/tap karne par phone keyboard nahi aa raha tha.
- Mobile se screen trackpad ki tarah use nahi ho rahi thi; mouse jaisa absolute jump hota tha.

## Ab kya hota hai (auto-detect, default sahi)

Viewer khud detect karta hai (aur toolbar se override ho sakta hai, browser me yaad rehta hai):

**Pointer**
- Mouse/trackpad mila (`any-pointer: fine`) → bilkul mouse jaisa: pointer jahan, cursor wahan.
- Sirf touch (phone) → **trackpad mode**:
  - ek ungli drag = cursor relative move,
  - tap = left click,
  - long-press ya two-finger tap = right click,
  - two-finger drag = scroll (content ungli ke saath).
- Force: `Pointer: auto / mouse / trackpad`.

**Keyboard**
- Phone par default: tap karte hi hidden input focus hota hai → **phone ka software keyboard** khulta hai; type kiya hua char, Backspace, Enter, arrows host tak jaate hain; `Keyboard` button se open/close.
- Desktop par default: **physical keyboard** direct kaam karta hai (keyboard button chhupa rehta hai).
- Force: `Keys: auto / phone / physical`.

## Saath me fix

- Mouse wheel inverted tha — ab browser ki direction follow karta hai.
- Server naya `move_rel` action validate karta hai (per event max 1 screen) aur monitor ke andar clamp karta hai.
- Terminal ka flaky test (redirected stdin par `timeout` turant exit ho jata tha) `ping` + poll par shift kiya.

## Verification

- `memory/evidence/mobile-input.txt` — Pixel-class profile: 13/13 PASS (trackpad drag, tap click + keyboard focus, two-finger scroll/right-click, typing/backspace, desktop mouse/keyboard auto).
- `memory/evidence/publish-v021.txt` — origin/main = 47 product files, v0.2.1, no tests/memory/CI/data.
- 264 tests + ruff clean.

## Release

- https://github.com/RishuBurnwal/lumadesk/releases/tag/v0.2.1 (latest)
- v0.2.0 aur v0.1.0 pages par ab v0.2.1 ka note hai.