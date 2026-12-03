;Bay Bay Installer Script
Unicode true
SetCompressor /SOLID lzma

!define APP_NAME "Bay Bay"
!define APP_VERSION "4.0.8"
!define APP_VERSION_WIN "4.0.8.0"
!define APP_PUBLISHER "Bay Bay"
!define APP_URL "https://github.com/mlk0622/BayBay"
!define APP_DIR "BayBay-win32-x64"

Name "${APP_NAME}"
OutFile "Bay.Bay.Setup.${APP_VERSION}.exe"
InstallDir "$LOCALAPPDATA\${APP_NAME}"
InstallDirRegKey HKCU "Software\${APP_NAME}" ""
RequestExecutionLevel user
AutoCloseWindow true

!define MUI_BGCOLOR "F2EFF6"
!define MUI_TEXTCOLOR "121214"
!define MUI_HEADERIMAGE
!define MUI_HEADERIMAGE_BITMAP "installer_header.bmp"
!define MUI_HEADERIMAGE_RIGHT
!define MUI_WELCOMEFINISHPAGE_BITMAP "installer_welcome.bmp"
!define MUI_UNWELCOMEFINISHPAGE_BITMAP "installer_welcome.bmp"

!include MUI2.nsh

!define MUI_ABORTWARNING
!define MUI_ICON "door_logo.ico"
!define MUI_UNICON "door_logo.ico"

!insertmacro MUI_PAGE_INSTFILES

!insertmacro MUI_UNPAGE_WELCOME
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_UNPAGE_FINISH

!insertmacro MUI_LANGUAGE "French"

VIProductVersion "${APP_VERSION_WIN}"
VIAddVersionKey /LANG=${LANG_FRENCH} "ProductName" "${APP_NAME}"
VIAddVersionKey /LANG=${LANG_FRENCH} "CompanyName" "${APP_PUBLISHER}"
VIAddVersionKey /LANG=${LANG_FRENCH} "LegalCopyright" "© ${APP_PUBLISHER}"
VIAddVersionKey /LANG=${LANG_FRENCH} "FileDescription" "${APP_NAME} Setup"
VIAddVersionKey /LANG=${LANG_FRENCH} "FileVersion" "${APP_VERSION_WIN}"
VIAddVersionKey /LANG=${LANG_FRENCH} "ProductVersion" "${APP_VERSION_WIN}"

Section "MainSection" SEC01
  ; Terminate running BayBay processes WITHOUT /T so this installer never kills itself
  nsExec::Exec 'taskkill /F /IM BayBay.exe'
  nsExec::Exec 'taskkill /F /IM "Bay Bay.exe"'
  nsExec::Exec 'taskkill /F /IM BayBay.exe.tmp'
  Sleep 1500

  SetOutPath "$INSTDIR"
  SetOverwrite on
  File /r "electron-app\dist-simple\${APP_DIR}\*.*"

  CreateDirectory "$SMPROGRAMS\${APP_NAME}"
  CreateShortCut "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk" "$INSTDIR\BayBay.exe" "" "$INSTDIR\BayBay.exe" 0
  CreateShortCut "$DESKTOP\${APP_NAME}.lnk" "$INSTDIR\BayBay.exe" "" "$INSTDIR\BayBay.exe" 0
  CreateShortCut "$SMPROGRAMS\${APP_NAME}\Désinstaller.lnk" "$INSTDIR\uninstall.exe"
SectionEnd

Section -AdditionalIcons
  WriteIniStr "$INSTDIR\${APP_NAME}.url" "InternetShortcut" "URL" "${APP_URL}"
  CreateShortCut "$SMPROGRAMS\${APP_NAME}\Site Web.lnk" "$INSTDIR\${APP_NAME}.url"
SectionEnd

Section -Post
  WriteUninstaller "$INSTDIR\uninstall.exe"
  WriteRegStr HKCU "Software\${APP_NAME}" "" $INSTDIR
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_NAME}" "DisplayName" "${APP_NAME}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_NAME}" "UninstallString" "$INSTDIR\uninstall.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_NAME}" "DisplayIcon" "$INSTDIR\BayBay.exe,0"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_NAME}" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_NAME}" "URLInfoAbout" "${APP_URL}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_NAME}" "Publisher" "${APP_PUBLISHER}"
  WriteRegStr HKCU "Software\Classes\AppUserModelId\com.baybay.gestionlocative" "DisplayName" "${APP_NAME}"
  WriteRegStr HKCU "Software\Classes\AppUserModelId\com.baybay.gestionlocative" "Icon" "$INSTDIR\BayBay.exe,0"

  ; Relaunch updated app immediately after install finishes (works in both GUI and /S silent mode)
  Exec '"$INSTDIR\BayBay.exe"'
SectionEnd

Section Uninstall
  nsExec::Exec 'taskkill /F /IM BayBay.exe'
  nsExec::Exec 'taskkill /F /IM "Bay Bay.exe"'
  Sleep 1000

  Delete "$INSTDIR\${APP_NAME}.url"
  Delete "$INSTDIR\uninstall.exe"

  RMDir /r "$INSTDIR"

  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_NAME}"
  DeleteRegKey /ifempty HKCU "Software\${APP_NAME}"
  DeleteRegKey HKCU "Software\Classes\AppUserModelId\com.baybay.gestionlocative"

  Delete "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk"
  Delete "$SMPROGRAMS\${APP_NAME}\Site Web.lnk"
  Delete "$SMPROGRAMS\${APP_NAME}\Désinstaller.lnk"
  Delete "$DESKTOP\${APP_NAME}.lnk"

  RMDir /r "$SMPROGRAMS\${APP_NAME}"
SectionEnd
