@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Muse Gateway
rem Clear any environment variable masking cmd.exe's dynamic ERRORLEVEL.
set "ERRORLEVEL="
set "RUN="
set "TAG="
set "CHECK=import sys,tkinter;sys.exit(sys.version_info < (3,11))"
rem Only probe installed interpreters. The user can choose to install Python.
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
set "PYLAUNCHER_ALLOW_INSTALL="
set "PYLAUNCHER_ALWAYS_INSTALL="
set "PYLAUNCHER_DRYRUN="
pushd "%~dp0" || goto badfolder
if not exist "scripts\muse_facil.py" goto incomplete
if defined MUSE_GW_PYTHON goto override

if not exist ".venv\Scripts\python.exe" goto launcher
set "RUN=.venv\Scripts\python.exe"
"%RUN%" -I -c "%CHECK%" >nul 2>&1
if "%ERRORLEVEL%"=="0" goto run

:launcher
set "RUN=py.exe"
for %%V in (3.13 3.12 3.11 3) do if not defined TAG call :probe %%V
if defined TAG goto run

set "RUN=python.exe"
"%RUN%" -I -c "%CHECK%" >nul 2>&1
if "%ERRORLEVEL%"=="0" goto run
goto nopython

:probe
rem Check outside the FOR block. A negative exit code is also a failure.
py.exe -%1 -I -c "%CHECK%" >nul 2>&1
if "%ERRORLEVEL%"=="0" set "TAG=-%1"
exit /b 0

:override
set "RUN=%MUSE_GW_PYTHON%"
if not exist "%RUN%" goto badoverride
"%RUN%" -I -c "%CHECK%"
if not "%ERRORLEVEL%"=="0" goto badoverride

:run
"%RUN%" %TAG% -I -X utf8 "scripts\muse_facil.py"
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" goto failed
popd
exit /b 0

:failed
echo.
echo O assistente do Muse terminou com erro. Codigo %RC%.
echo Confira a mensagem acima antes de fechar esta janela.
popd
pause
exit /b %RC%

:badoverride
echo Confira MUSE_GW_PYTHON. Indique um python.exe 3.11 ou superior com Tcl/Tk.
echo Remova a variavel para voltar a deteccao automatica.
goto fail

:incomplete
echo Falta scripts\muse_facil.py. Extraia o ZIP completo do muse-gateway.
echo Deixe este arquivo na mesma pasta que server.py.
goto fail

:nopython
echo O Muse precisa do Python 3.11 ou mais recente com Tcl/Tk e pip.
echo Nenhum Python compativel foi encontrado.
echo.
echo Se voce usa o Python Install Manager, abra o terminal e rode:
echo     py install 3.13
echo     py -3.13 -c "import tkinter; print('Python OK')"
echo Se o comando py nao funcionar, instale pelo site oficial:
echo     https://www.python.org/downloads/windows/
echo Depois abra este arquivo novamente.

:fail
popd
pause
exit /b 1

:badfolder
echo Nao consegui acessar a pasta do Muse. Extraia o projeto em uma pasta local.
pause
exit /b 1
