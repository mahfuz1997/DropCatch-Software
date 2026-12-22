; A private DropCatch installer: the official Windows build plus your own sales-statistics CSVs
; (e.g. NameBio's keyword and extension stats), which DropCatch imports on first start.
; Build it yourself and keep the result private: never publish an installer that contains licensed data.
;   1. unzip DropCatch-<version>-windows-portable.zip from a release
;   2. put your CSVs in a folder
;   3. makensis -DVERSION=0.11.0 -DSRC=<unzipped DropCatch folder> -DSALES=<csv folder> -DOUT=DropCatch-setup.exe DropCatch-with-sales.nsi
; makensis runs on Windows, macOS and Linux (apt install nsis).
Unicode true
!include "MUI2.nsh"
!include "x64.nsh"

Name "DropCatch ${VERSION}"
OutFile "${OUT}"
RequestExecutionLevel user
InstallDir "$LOCALAPPDATA\Programs\DropCatch"
InstallDirRegKey HKCU "Software\DropCatch-Private" "InstallDir"
SetCompressor /SOLID lzma
!define MUI_ICON "${SRC}\_internal\dropcatch\web\static\favicon.ico"
!define MUI_UNICON "${SRC}\_internal\dropcatch\web\static\favicon.ico"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "$INSTDIR\DropCatch.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Start DropCatch now"
!define UNINST "Software\Microsoft\Windows\CurrentVersion\Uninstall\DropCatch-Private"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "${SRC}\LICENSE.txt"
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "DropCatch needs 64-bit Windows."
    Abort
  ${EndIf}
FunctionEnd

Section "DropCatch (required)" SecMain
  SectionIn RO
  nsExec::Exec 'taskkill /IM DropCatch.exe /F'
  Sleep 800
  SetOutPath "$INSTDIR"
  File /r /x portable.txt "${SRC}\*.*"
  Delete "$INSTDIR\portable.txt"
  CreateDirectory "$SMPROGRAMS\DropCatch"
  CreateShortcut "$SMPROGRAMS\DropCatch\DropCatch.lnk" "$INSTDIR\DropCatch.exe"
  CreateShortcut "$SMPROGRAMS\DropCatch\Read me.lnk" "$INSTDIR\README.txt"
  CreateShortcut "$SMPROGRAMS\DropCatch\Uninstall DropCatch.lnk" "$INSTDIR\uninstall.exe"
  WriteUninstaller "$INSTDIR\uninstall.exe"
  WriteRegStr HKCU "Software\DropCatch-Private" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "${UNINST}" "DisplayName" "DropCatch ${VERSION} (with sales statistics)"
  WriteRegStr HKCU "${UNINST}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINST}" "Publisher" "DropCatch Software"
  WriteRegStr HKCU "${UNINST}" "DisplayIcon" "$INSTDIR\DropCatch.exe"
  WriteRegStr HKCU "${UNINST}" "UninstallString" '"$INSTDIR\uninstall.exe"'
  WriteRegDWORD HKCU "${UNINST}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINST}" "NoRepair" 1
SectionEnd

Section "Sales statistics" SecSales
  SectionIn RO
  SetOutPath "$INSTDIR\sales"
  File "${SALES}\*.csv"
SectionEnd

Section "Desktop shortcut" SecDesktop
  CreateShortcut "$DESKTOP\DropCatch.lnk" "$INSTDIR\DropCatch.exe"
SectionEnd

Section /o "Start DropCatch when I sign in (keeps scheduled windows running)" SecStartup
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "DropCatch" '"$INSTDIR\DropCatch.exe" --background'
SectionEnd

Section "Uninstall"
  nsExec::Exec 'taskkill /IM DropCatch.exe /F'
  Sleep 800
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "DropCatch"
  Delete "$DESKTOP\DropCatch.lnk"
  RMDir /r "$SMPROGRAMS\DropCatch"
  RMDir /r "$INSTDIR"
  DeleteRegKey HKCU "${UNINST}"
  DeleteRegKey HKCU "Software\DropCatch-Private"
  ; Your data in %APPDATA%\DropCatch is kept, so a reinstall keeps your accounts and history.
SectionEnd
