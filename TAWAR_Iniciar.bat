@echo off
setlocal
title TAWAR - Inicio local
cd /d "%~dp0"
echo ============================================
echo             TAWAR - Sistema local
echo ============================================
if not exist "pyproject.toml" (
 echo [ERROR] Coloque este launcher en la raiz del repositorio.
 pause
 exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://127.0.0.1:8000/health; $j=$r.Content | ConvertFrom-Json; if ($r.StatusCode -eq 200 -and $j.status -eq 'ok') { exit 0 } } catch {}; exit 1"
if %errorlevel% equ 0 (
 echo TAWAR ya esta activo en http://127.0.0.1:8000
 start "" "http://127.0.0.1:8000"
 exit /b 0
)
where uv >nul 2>nul
if errorlevel 1 (
 echo [ERROR] No se encuentra uv. Instale: https://docs.astral.sh/uv/
 pause
 exit /b 1
)
echo Iniciando servidor TAWAR en otra ventana...
start "TAWAR - Servidor" cmd /k "cd /d ""%~dp0"" && uv run python -m tawar"
echo Esperando health check...
for /l %%i in (1,1,45) do (
 powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://127.0.0.1:8000/health; $j=$r.Content | ConvertFrom-Json; if ($r.StatusCode -eq 200 -and $j.status -eq 'ok') { exit 0 } } catch {}; exit 1"
 if not errorlevel 1 (
  echo TAWAR esta listo. Abriendo navegador...
  start "" "http://127.0.0.1:8000"
  exit /b 0
 )
 timeout /t 1 /nobreak >nul
)
echo [AVISO] No hubo respuesta saludable en 45 segundos.
echo Revise la ventana "TAWAR - Servidor" para ver errores.
pause
exit /b 1
