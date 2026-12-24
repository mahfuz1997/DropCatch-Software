DropCatch
=========

Start it: double-click DropCatch. It opens in its own window. The first time,
choose an admin username and password.

Closing the window does not stop DropCatch: it keeps running in the system tray
(by the clock; it may be under the ^ arrow), because scheduled windows,
auto-register and price alerts only run while DropCatch is running.

The tray icon
  Click it:        open the DropCatch window
  Right-click it:  Open DropCatch, Start when I sign in (on/off),
                   Open data folder, Open in web browser, Quit DropCatch

The window is drawn by Microsoft Edge WebView2, which is part of Windows 10 and
11. If a PC doesn't have it, DropCatch says so and opens in the web browser
instead.

Where your data is kept
  Installed version:  %APPDATA%\DropCatch\dropcatch.db
  Zip version:        the "data" folder next to DropCatch.exe
                      (because portable.txt is present)
A backup is made every day in "backups\daily" next to dropcatch.db. Under
Settings > Backups you can add a second folder on another disk, and restore an
older copy. Backups hold your registrar API keys, so keep them private.

Updating
  When a new version is out, an Update button appears at the top of the window.
  Press it, then "Install and restart". Your data is kept, and backed up first
  in the "backups" folder next to dropcatch.db. If something goes wrong the old
  version is put back; details are in update.log in the data folder.

Sales statistics (optional)
  Put keyword or extension sales-stats CSVs (for example NameBio's stats files)
  in a "sales" folder next to DropCatch.exe or next to dropcatch.db. They are
  imported when DropCatch starts, and again whenever a file changes. Domain
  scoring then uses real keyword sales. The data stays on your computer.

Forgot the admin password? Open a Command Prompt in this folder and run:
  dropcatch-cli reset-admin --username admin

Command-line use (same as the `dropcatch` command), with the same data:
  dropcatch-cli check example.com
  dropcatch-cli --help

If something goes wrong, the details are in dropcatch.log in the data folder
(older ones in dropcatch.old.log).

Windows may warn that the program is from an unknown publisher, because it is
not code-signed. Choose "More info" then "Run anyway" if you trust this copy.

Source code and help: https://github.com/mahfuz1997/DropCatch-Software
