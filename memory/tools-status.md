UTC: 2026-11-29T05:24:44.2389851+05:30
local: 2026-11-29T05:24:44.273707

=== OS ===
platform: Windows-11-10.0.26300-SP0
version : 10.0.26300
machine : AMD64
$ powershell -NoProfile -Command (Get-CimInstance Win32_OperatingSystem).Caption
Microsoft Windows 11 Home Single Language
exit=0

$ powershell -NoProfile -Command (Get-CimInstance Win32_ComputerSystem).SystemType
x64-based PC
exit=0

=== Python ===
executable: C:\Python315\python.exe
version   : 3.15.0 (tags/v3.15.0:d220409, Oct  9 2026, 11:55:56) [MSC v.1951 64 bit (AMD64)]
$ py -0p
-V:3.15 *        C:\Python315\python.exe
 -V:3.14          C:\Python314\python.exe
 -V:3.12          C:\Users\rishu\AppData\Local\Programs\Python\Python312\python.exe
 -V:Astral/CPython3.11.15 C:\Users\rishu\AppData\Roaming\uv\python\cpython-3.11.15-windows-x86_64-none\python.exe
exit=0

=== Display / session ===
SESSIONNAME: Console
XDG_SESSION_TYPE: None
DISPLAY: None
$ powershell -NoProfile -Command (Get-Process -Id $PID).SessionId
1
exit=0

=== Tools ===
git            -> C:\Program Files\Git\cmd\git.EXE
gh             -> C:\Program Files\GitHub CLI\gh.EXE
pip            -> C:\Python315\Scripts\pip.EXE
ngrok          -> c:\users\rishu\appdata\roaming\python\python314\scripts\ngrok.EXE
cloudflared    -> NOT FOUND
node           -> C:\Program Files\nodejs\node.EXE
bash           -> C:\WINDOWS\system32\bash.EXE

$ git --version
git version 2.55.0.windows.3
exit=0

$ git status --porcelain
?? .ohmyagent/
?? memory/
exit=0

$ git branch --show-current
main
exit=0

$ gh --version
gh version 2.96.0 (2026-07-02)
https://github.com/cli/cli/releases/tag/v2.96.0
exit=0

$ gh auth status
github.com
  ✓ Logged in to github.com account RishuBurnwal (keyring)
  - Active account: true
  - Git operations protocol: https
  - Token: gho_************************************
  - Token scopes: 'gist', 'read:org', 'repo', 'workflow'

  ✓ Logged in to github.com account rishukmr (keyring)
  - Active account: false
  - Git operations protocol: https
  - Token: gho_************************************
  - Token scopes: 'gist', 'read:org', 'repo'
exit=0

$ node --version
v24.22.0
exit=0

$ ngrok version
Downloading ngrok ...
Downloading ngrok: 0%
Downloading ngrok: 1%
Downloading ngrok: 2%
Downloading ngrok: 3%
Downloading ngrok: 4%
Downloading ngrok: 5%
Downloading ngrok: 6%
Downloading ngrok: 7%
Downloading ngrok: 8%
Downloading ngrok: 9%
Downloading ngrok: 10%
Downloading ngrok: 11%
Downloading ngrok: 12%
Downloading ngrok: 13%
Downloading ngrok: 14%
Downloading ngrok: 15%
Downloading ngrok: 16%
Downloading ngrok: 17%
Downloading ngrok: 18%
Downloading ngrok: 19%
Downloading ngrok: 20%
Downloading ngrok: 21%
Downloading ngrok: 22%
Downloading ngrok: 23%
Downloading ngrok: 24%
Downloading ngrok: 25%
Downloading ngrok: 26%
Downloading ngrok: 27%
Downloading ngrok: 28%
Downloading ngrok: 29%
Downloading ngrok: 30%
Downloading ngrok: 31%
Downloading ngrok: 32%
Downloading ngrok: 33%
Downloading ngrok: 34%
Downloading ngrok: 35%
Downloading ngrok: 36%
Downloading ngrok: 37%
Downloading ngrok: 38%
Downloading ngrok: 39%
Downloading ngrok: 40%
Downloading ngrok: 41%
Downloading ngrok: 42%
Downloading ngrok: 43%
Downloading ngrok: 44%
Downloading ngrok: 45%
Downloading ngrok: 46%
Downloading ngrok: 47%
Downloading ngrok: 48%
Downloading ngrok: 49%
Downloading ngrok: 50%
Downloading ngrok: 51%
Downloading ngrok: 52%
Downloading ngrok: 53%
Downloading ngrok: 54%
Downloading ngrok: 55%
Downloading ngrok: 56%
Downloading ngrok: 57%
Downloading ngrok: 58%
Downloading ngrok: 59%
Downloading ngrok: 60%
Downloading ngrok: 61%
Downloading ngrok: 62%
Downloading ngrok: 63%
Downloading ngrok: 64%
Downloading ngrok: 65%
Downloading ngrok: 66%
Downloading ngrok: 67%
Downloading ngrok: 68%
Downloading ngrok: 69%
Downloading ngrok: 70%
Downloading ngrok: 71%
Downloading ngrok: 72%
Downloading ngrok: 73%
Downloading ngrok: 74%
Downloading ngrok: 75%
Downloading ngrok: 76%
Downloading ngrok: 77%
Downloading ngrok: 78%
Downloading ngrok: 79%
Downloading ngrok: 80%
Downloading ngrok: 81%
Downloading ngrok: 82%
Downloading ngrok: 83%
Downloading ngrok: 84%
Downloading ngrok: 85%
Downloading ngrok: 86%
Downloading ngrok: 87%
Downloading ngrok: 88%
Downloading ngrok: 89%
Downloading ngrok: 90%
Downloading ngrok: 91%
Downloading ngrok: 92%
Downloading ngrok: 93%
Downloading ngrok: 94%
Downloading ngrok: 95%
Downloading ngrok: 96%
Downloading ngrok: 97%
Downloading ngrok: 98%
Downloading ngrok: 99%
Downloading ngrok: 100%
                                                                                                    
Installing ngrok ... 
                                                                                                    
ngrok version 3.39.13
pyngrok version 7.2.0
exit=0

=== Python installs ===
$ py -0p
-V:3.15 *        C:\Python315\python.exe
 -V:3.14          C:\Python314\python.exe
 -V:3.12          C:\Users\rishu\AppData\Local\Programs\Python\Python312\python.exe
 -V:Astral/CPython3.11.15 C:\Users\rishu\AppData\Roaming\uv\python\cpython-3.11.15-windows-x86_64-none\python.exe
exit=0

