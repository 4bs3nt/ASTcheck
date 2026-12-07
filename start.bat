@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

python --version >nul 2>nul
if errorlevel 1 goto no_python

python -c "import fastapi, uvicorn, jinja2, multipart" >nul 2>nul
if errorlevel 1 goto install

goto run

:no_python
echo Python 3.10+ не знайдено в PATH.
echo Установіть Python і запустіть start.bat знову.
pause
exit /b 1

:install
echo Установлюємо залежності для веб-інтерфейсу...
python -m pip install -r requirements.txt
if errorlevel 1 goto install_failed
goto run

:install_failed
echo Не вдалося встановити залежності.
pause
exit /b 1

:run
echo Запускаємо ASTCheck на http://127.0.0.1:8000/
python -m astcheck.web
if errorlevel 1 pause
endlocal
