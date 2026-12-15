DropCatch
=========

Start it: double-click DropCatch.exe. No window opens: DropCatch puts an icon
in the system tray (by the clock; it may be under the ^ arrow) and opens the
console in your browser (http://127.0.0.1:3000). The first time, choose an
admin username and password.

The tray icon
  Click it:        open the console
  Right-click it:  Open console, Start when I sign in (on/off),
                   Open data folder, Quit DropCatch

Scheduled windows, auto-register and price alerts only run while DropCatch is
running, so leave it in the tray. Closing the browser tab does not stop it;
"Quit DropCatch" does.

Where your data is kept
  Installed version:  %APPDATA%\DropCatch\dropcatch.db
  Zip version:        the "data" folder next to DropCatch.exe
                      (because portable.txt is present)
Back up dropcatch.db to keep your accounts, watches and history. It holds your
registrar API keys, so keep the backup private.

Forgot the admin password? Open a Command Prompt in this folder and run:
  dropcatch-cli reset-admin --username admin

Command-line use (same as the `dropcatch` command), with the same data:
  dropcatch-cli check example.com
  dropcatch-cli --help

If something goes wrong, the details are in dropcatch.log in the data folder.

Windows may warn that the program is from an unknown publisher, because it is
not code-signed. Choose "More info" then "Run anyway" if you trust this copy.

Source code and help: https://github.com/mahfuz1997/DropCatch-Software
