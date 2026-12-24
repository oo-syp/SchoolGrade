@echo off
rem ============================================================
rem  Сборка SchoolGrade 2.x для Windows 7 - 11: x86 и x64
rem  Нужен Python 3.8.10 (последний для Windows 7):
rem    32-битный - обязательно (Windows x86 executable installer),
rem    64-битный - по желанию (Windows x86-64 executable installer).
rem  https://www.python.org/downloads/release/python-3810/
rem
rem  Результат - папка dist\release (всё выложить в выпуск GitHub):
rem    SchoolGrade_<версия>_x86.zip, SchoolGrade_<версия>_x64.zip, SchoolGrade.exe (32 бит),
rem    SHA256SUMS.txt и SHA256SUMS.sig - подпись выпуска.
rem  Ключ подписи: %USERPROFILE%\SchoolRelease\syp_release_ed25519.key
rem  (создаётся при первой сборке; сделайте копию, без него обновления не установятся).
rem
rem  Без интернета: положите файлы .whl в папку wheels\ (см. BUILD.md).
rem  Если мешает прокси: set SG_NO_PROXY=1 перед запуском.
rem ============================================================
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 (
  echo [!] Не найден py launcher. Установите Python 3.8.10 с отмеченным "py launcher".
  goto :err
)
py -3.8-32 -c "import sys" 2>nul
if errorlevel 1 (
  echo [!] Не найден 32-битный Python 3.8 ^(py -3.8-32^). Он нужен для Windows 7 x86.
  goto :err
)
set HAVE64=1
py -3.8-64 -c "import sys" 2>nul
if errorlevel 1 (
  set HAVE64=0
  echo [i] 64-битный Python 3.8 не найден - соберу только x86 ^(он работает и на x64^).
)

rem --- прокси: старый pip не понимает адрес прокси вида https://...
if "%SG_NO_PROXY%"=="1" (
  set HTTP_PROXY=
  set HTTPS_PROXY=
  set NO_PROXY=*
) else (
  py -3.8-32 tools\fix_proxy.py > "%TEMP%\sg_proxy.cmd"
  call "%TEMP%\sg_proxy.cmd"
)

rem --- ключ подписи: открытый ключ записывается в программу до сборки
py -3.8-32 tools\release.py write-key schoolgrade || goto :err

call :build x86 -3.8-32 || goto :err
if "%HAVE64%"=="1" call :build x64 -3.8-64 || goto :err

set HTTP_PROXY=
set HTTPS_PROXY=
py -3.8-32 tools\release.py package SchoolGrade schoolgrade || goto :err
py -3.8-32 tools\release.py sign || goto :err

echo.
echo ============================================================
echo  Готово: папка dist\release
echo  Выложите в выпуск GitHub ВСЕ файлы из неё, включая
echo  SHA256SUMS.txt и SHA256SUMS.sig - без них программы 2.0
echo  не установят обновление автоматически.
echo ============================================================
pause
exit /b 0

rem ------------------------------------------------------------
:build
echo.
echo ===== Сборка %1 =====
if not exist .venv-%1 (
  py %2 -m venv .venv-%1 || exit /b 1
)
if exist wheels\*.whl (
  .venv-%1\Scripts\python -m pip install --no-index --find-links wheels -r requirements-dev.txt || goto :pipfail
) else (
  .venv-%1\Scripts\python -m pip install --upgrade "pip<25" >nul 2>nul
  .venv-%1\Scripts\python -m pip install -r requirements-dev.txt || goto :pipfail
)
if "%1"=="x86" (
  echo Проверка ^(автотесты^)...
  set NO_PROXY=127.0.0.1,localhost
  .venv-%1\Scripts\python -m unittest discover tests || exit /b 1
)
if exist build\%1 rmdir /s /q build\%1
if exist dist\%1\SchoolGrade.exe del /q dist\%1\SchoolGrade.exe
.venv-%1\Scripts\pyinstaller --noconfirm --clean --distpath dist\%1 --workpath build\%1 SchoolGrade.spec || exit /b 1
exit /b 0

:pipfail
echo.
echo [ОШИБКА] Не удалось скачать PyInstaller.
echo  1) Отключите VPN / прокси и запустите снова, или
echo  2) Выполните: set SG_NO_PROXY=1  и затем build.bat, или
echo  3) На другом компьютере скачайте файлы и положите в папку wheels\ :
echo     py -3.8-32 -m pip download pyinstaller==5.13.2 -d wheels
echo     py -3.8-64 -m pip download pyinstaller==5.13.2 -d wheels
pause
exit /b 1

:err
echo.
echo [ОШИБКА] Сборка не выполнена.
pause
exit /b 1
