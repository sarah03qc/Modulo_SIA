@echo off
rem Inicia el chatbot multibase SIA-CENCINAI (Paso 6) en modo de desarrollo local con datos sinteticos.
rem Solo escucha en 127.0.0.1: no queda accesible desde otros equipos.
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
if not exist ".venv\Scripts\python.exe" (echo Falta el entorno .venv; consulta el README. & pause & exit /b 1)
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501 --browser.gatherUsageStats false
pause
