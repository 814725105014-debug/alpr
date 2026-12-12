; VISION AI setup wizard (NSIS 3).
; Built by installer/build_windows.sh, which passes VERSION, STAGE (the prepared files) and OUTFILE.
;
; Installs for the current Windows user only (no administrator password needed) into
; %LOCALAPPDATA%\Programs\VISION AI. Records and photos live separately in
; %LOCALAPPDATA%\VISION AI\data, so reinstalling or upgrading never touches them.

Unicode true
SetCompressor /SOLID lzma
SetCompressorDictSize 64
RequestExecutionLevel user
ManifestDPIAware true

!include MUI2.nsh
!include x64.nsh
!include WinVer.nsh
!include LogicLib.nsh

!ifndef VERSION
  !error "VERSION is not set"
!endif
!define APP "VISION AI"
!define UNINSTKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\VISION AI"
!define DATADIR "$LOCALAPPDATA\VISION AI\data"
!define LAUNCH_ARGS '-m vision_ai.desktop --models-dir "$INSTDIR\models"'

Name "${APP}"
Caption "${APP} ${VERSION} Setup"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Programs\VISION AI"
InstallDirRegKey HKCU "Software\VISION AI" "InstallDir"
BrandingText "VISION AI ${VERSION} - in collaboration with SRM TRP Engineering College"

VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "${APP}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "FileDescription" "${APP} setup"
VIAddVersionKey "LegalCopyright" "MIT licence"

!define MUI_ICON "${STAGE}\art\vision-ai.ico"
!define MUI_UNICON "${STAGE}\art\vision-ai.ico"
!define MUI_WELCOMEFINISHPAGE_BITMAP "${STAGE}\art\wizard.bmp"
!define MUI_UNWELCOMEFINISHPAGE_BITMAP "${STAGE}\art\wizard.bmp"
!define MUI_HEADERIMAGE
!define MUI_HEADERIMAGE_RIGHT
!define MUI_HEADERIMAGE_BITMAP "${STAGE}\art\header.bmp"
!define MUI_HEADERIMAGE_UNBITMAP "${STAGE}\art\header.bmp"
!define MUI_ABORTWARNING

!define MUI_WELCOMEPAGE_TITLE "Welcome to VISION AI ${VERSION}"
!define MUI_WELCOMEPAGE_TEXT "VISION AI reads the number plates of vehicles at the campus gate and keeps a searchable entry and exit log.$\r$\n$\r$\nDeveloped in collaboration with SRM TRP Engineering College, Tiruchirappalli.$\r$\n$\r$\nEverything runs on this computer. No internet connection and no paid service are needed, and no camera picture leaves this PC.$\r$\n$\r$\nClick Next to continue."
!insertmacro MUI_PAGE_WELCOME
!define MUI_LICENSEPAGE_TEXT_TOP "VISION AI is free software under the MIT licence."
!insertmacro MUI_PAGE_LICENSE "${STAGE}\LICENSE.txt"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_TITLE "VISION AI is installed"
!define MUI_FINISHPAGE_TEXT "Start VISION AI from the desktop or the Start menu. The dashboard opens in your web browser.$\r$\n$\r$\nOn the first start you create the administrator account, then add the gate camera under Settings > Cameras."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Start VISION AI now"
!define MUI_FINISHPAGE_RUN_FUNCTION LaunchApp
!define MUI_FINISHPAGE_SHOWREADME "$INSTDIR\START-HERE.txt"
!define MUI_FINISHPAGE_SHOWREADME_TEXT "Show the quick-start guide"
!define MUI_FINISHPAGE_SHOWREADME_NOTCHECKED
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "VISION AI needs 64-bit Windows 10 or 11." /SD IDOK
    Abort
  ${EndIf}
  ${IfNot} ${AtLeastWin10}
    MessageBox MB_ICONSTOP "VISION AI needs Windows 10 or 11." /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

Function LaunchApp
  Exec '"$INSTDIR\python\pythonw.exe" ${LAUNCH_ARGS}'
FunctionEnd

; A running VISION AI keeps python312.dll open; files in use cannot be replaced.
!macro WaitUntilClosed
  ${If} ${FileExists} "$INSTDIR\python\python312.dll"
    retry_open:
    ClearErrors
    FileOpen $0 "$INSTDIR\python\python312.dll" a
    ${If} ${Errors}
      MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "VISION AI is running.$\r$\n$\r$\nClick 'Stop VISION AI' in its window, then click Retry." /SD IDCANCEL IDRETRY retry_open
      Abort
    ${EndIf}
    FileClose $0
  ${EndIf}
!macroend

Section "VISION AI" SecMain
  SectionIn RO
  !insertmacro WaitUntilClosed
  ; Replace the program cleanly on upgrade; the data folder is elsewhere and is not touched.
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\models"
  SetOutPath "$INSTDIR"
  DetailPrint "Copying VISION AI, Python and the AI models..."
  File /r "${STAGE}\app\*.*"
  File "/oname=vision-ai.ico" "${STAGE}\art\vision-ai.ico"
  CreateDirectory "${DATADIR}"

  WriteUninstaller "$INSTDIR\Uninstall VISION AI.exe"
  WriteRegStr HKCU "Software\VISION AI" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayName" "${APP}"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTKEY}" "Publisher" "VISION AI project, SRM TRP Engineering College"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayIcon" "$INSTDIR\vision-ai.ico"
  WriteRegStr HKCU "${UNINSTKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTKEY}" "UninstallString" '"$INSTDIR\Uninstall VISION AI.exe"'
  WriteRegStr HKCU "${UNINSTKEY}" "QuietUninstallString" '"$INSTDIR\Uninstall VISION AI.exe" /S'
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoRepair" 1
  WriteRegDWORD HKCU "${UNINSTKEY}" "EstimatedSize" ${SIZE_KB}

  SetOutPath "$INSTDIR"
  CreateDirectory "$SMPROGRAMS\VISION AI"
  CreateShortCut "$SMPROGRAMS\VISION AI\VISION AI.lnk" "$INSTDIR\python\pythonw.exe" '${LAUNCH_ARGS}' "$INSTDIR\vision-ai.ico" 0 SW_SHOWNORMAL "" "Start the campus gate system and open the dashboard"
  CreateShortCut "$SMPROGRAMS\VISION AI\VISION AI records folder.lnk" "${DATADIR}" "" "" 0 SW_SHOWNORMAL "" "Database, vehicle photos and logs (back this folder up)"
  CreateShortCut "$SMPROGRAMS\VISION AI\Quick-start guide.lnk" "$INSTDIR\START-HERE.txt"
  CreateShortCut "$SMPROGRAMS\VISION AI\Uninstall VISION AI.lnk" "$INSTDIR\Uninstall VISION AI.exe"
  CreateShortCut "$DESKTOP\VISION AI.lnk" "$INSTDIR\python\pythonw.exe" '${LAUNCH_ARGS}' "$INSTDIR\vision-ai.ico" 0 SW_SHOWNORMAL "" "Start the campus gate system and open the dashboard"
SectionEnd

Section "Uninstall"
  !insertmacro WaitUntilClosed
  Delete "$DESKTOP\VISION AI.lnk"
  RMDir /r "$SMPROGRAMS\VISION AI"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\models"
  Delete "$INSTDIR\*.*"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${UNINSTKEY}"
  DeleteRegKey HKCU "Software\VISION AI"
  ${If} ${FileExists} "${DATADIR}\*.*"
    MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "Also delete the vehicle records, photos and user accounts?$\r$\n$\r$\nThey are in ${DATADIR}.$\r$\nChoose No to keep them for a later reinstall." /SD IDNO IDNO keep
    RMDir /r "${DATADIR}"
    RMDir "$LOCALAPPDATA\VISION AI"
    keep:
  ${EndIf}
SectionEnd
