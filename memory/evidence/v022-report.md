# Lumadesk 0.2.2 — pads + admin shell (Hinglish)

## Revert

- Auto keyboard/trackpad detection hata diya. Screen tap par keyboard **nahi** khulta, mode
  switch nahi hota; canvas hamesha exact mouse hai.

## Naye hot keys (toolbar ke shuru me)

**Trackpad** — border wala floating pad khulta hai, bilkul hardware trackpad jaisa:
- ek ungli drag = cursor move (relative)
- tap = left click
- 2-ungli tap = right click
- 2-ungli drag = scroll
- pehle hold (450ms) phir drag = left button dabba rehta hai → drag & drop
- neeche `Left click` / `Right click` buttons bhi hain

**Keyboard** — focused field khulta hai; wahi type karo to chars host par jaate hain; Backspace,
Enter, Tab, Esc, Delete, arrows bhi. Phone par isi pad se software keyboard khulta hai — screen
tap se nahi.

## Terminal: admin shell

Shell dropdown me friendly naam (Windows PowerShell, Command Prompt; macOS/Linux me Bash/Zsh/Sh)
aur `>_` icon ke bagal me naya dropdown: **Launch normally / Launch as administrator**.
- Windows: built-in sudo (inline). Agar sudo disabled hai aur Lumadesk elevated nahi hai to pane
  me saaf reason aata hai (silent fail nahi).
- macOS/Linux: `sudo` (fallback `pkexec`); password prompt usi terminal me.

## Fixes

- Trackpad/Keyboard buttons purane special-key handler me catch ho rahe the → khali key reject.
- `[hidden]` ko flex panels override kar rahe the → chhupe panel clicks rok rahe the.

## Verification

- `memory/evidence/pads-input.txt` — 18/18 PASS: no keyboard on screen tap, bordered pad, drag,
  tap-click, hold-drag (down→moves→up), two-finger right-click/scroll, pad buttons, keyboard
  typing/backspace/enter, shell labels + admin dropdown, admin request answered, desktop absolute.
- 275 tests + ruff clean.
- `memory/evidence/publish-v022.txt` — origin/main product-only, v0.2.2.

## Release

https://github.com/RishuBurnwal/lumadesk/releases/tag/v0.2.2 (latest)