@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Muse Gateway
pushd "%~dp0" || exit /b 1
if not exist "scripts\muse_facil.py" goto incomplete
set "RUN="
if defined MUSE_GW_PYTHON (
    if not exist "%MUSE_GW_PYTHON%" goto override
    set "RUN=%MUSE_GW_PYTHON%"
    goto run
)
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -I -c "import sys,tkinter;sys.exit(sys.version_info < (3,11))" >nul 2>&1
    if not errorlevel 1 (
        set "RUN=.venv\Scripts\python.exe"
        goto run
    )
)
where.exe py.exe >nul 2>&1
if not errorlevel 1 (
    for %%V in (3.13 3.12 3.11 3) do (
        py.exe -%%V -I -c "import sys,tkinter;sys.exit(sys.version_info < (3,11))" >nul 2>&1
        if not errorlevel 1 (
            set "TAG=-%%V"
            goto pythonlauncher
        )
    )
)
python.exe -I -c "import sys,tkinter;sys.exit(sys.version_info < (3,11))" >nul 2>&1
if errorlevel 1 goto nopython
set "RUN=python.exe"
:run
"%RUN%" -I -X utf8 "scripts\muse_facil.py"
goto result
:pythonlauncher
py.exe %TAG% -I -X utf8 "scripts\muse_facil.py"
:result
if not errorlevel 1 (
    popd
    exit /b 0
)
echo Nao foi possivel abrir o assistente. Veja a mensagem acima.
goto fail
:override
echo MUSE_GW_PYTHON aponta para um arquivo ausente. Corrija ou remova essa variavel.
goto fail
:incomplete
echo Extraia todo o ZIP antes de abrir Muse.cmd. Falta scripts\muse_facil.py.
goto fail
:nopython
echo Instale o Python 3.11 ou mais novo com Tcl/Tk e pip. Recomendado: 3.13.
echo https://www.python.org/downloads/windows/
echo Feche esta janela e abra Muse.cmd novamente depois da instalacao.
:fail
popd
pause
exit /b 1
