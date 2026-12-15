DropCatch
=========

Start it: double-click DropCatch.exe. A small window opens and the console opens
in your browser (http://127.0.0.1:3000). The first time, choose an admin
username and password.

Keep the DropCatch window open. Scheduled windows, auto-register and price
alerts only run while it is running. Close the window to stop it.

Where your data is kept
  Installed version:  %APPDATA%\DropCatch\dropcatch.db
  Zip version:        the "data" folder next to DropCatch.exe
                      (because portable.txt is present)
Back up dropcatch.db to keep your accounts, watches and history. It holds your
registrar API keys, so keep the backup private.

Forgot the admin password? Open a Command Prompt in this folder and run:
  DropCatch.exe reset-admin --username admin

Command-line use (same as the `dropcatch` command):
  DropCatch.exe check example.com
  DropCatch.exe --help

Windows may warn that the program is from an unknown publisher, because it is
not code-signed. Choose "More info" then "Run anyway" if you trust this copy.

Source code and help: https://github.com/mahfuz1997/DropCatch-Software
