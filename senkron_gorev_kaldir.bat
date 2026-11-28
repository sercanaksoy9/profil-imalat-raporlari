@echo off
rem Senkron gorevini bu bilgisayardan kaldirir (senkron yalniz fabrika bilgisayarinda calisir).
schtasks /Delete /F /TN "Profil Imalat Senkron"
pause
