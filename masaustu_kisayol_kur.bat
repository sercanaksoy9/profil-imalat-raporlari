@echo off
rem Masaustune ve Baslat menusune "Profil Imalat Raporlari" kisayolu ekler.
rem Kisayol panoyu kendi penceresinde, konsol acmadan baslatir (masaustu.pyw).
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$py = (Get-Command pythonw -ErrorAction SilentlyContinue).Source;" ^
  "if (-not $py) { $p = (Get-Command python).Source; $py = Join-Path (Split-Path $p) 'pythonw.exe' };" ^
  "$ws = New-Object -ComObject WScript.Shell;" ^
  "$yerler = @([Environment]::GetFolderPath('Desktop'), (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'));" ^
  "foreach ($y in $yerler) {" ^
  "  $k = $ws.CreateShortcut((Join-Path $y 'Profil Imalat Raporlari.lnk'));" ^
  "  $k.TargetPath = $py; $k.Arguments = '\"%~dp0masaustu.pyw\"';" ^
  "  $k.WorkingDirectory = '%~dp0'; $k.IconLocation = '%~dp0uygulama.ico';" ^
  "  $k.Description = 'Profil Imalat Uretim Raporlari'; $k.Save(); Write-Host ('Kisayol: ' + $y) }"
echo.
echo Tamam. Masaustundeki "Profil Imalat Raporlari" simgesine cift tiklayin.
pause
