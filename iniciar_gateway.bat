@echo off
rem ============================================================
rem  muse-gateway - gerenciador manual (menu)
rem
rem  Uso pessoal: iniciar/parar o gateway, configurar variaveis
rem  MUSE_* (setx = persiste no usuario, vale no proximo restart),
rem  ver status/log/API key e (re)instalar a tarefa agendada.
rem
rem  Producao hoje = tarefa agendada "muse-gateway"
rem    (trigger logon + RestartOnFailure 3x/1min) rodando
rem    scripts\start_gateway.cmd -> python server.py --port 18081
rem  Logs: %LOCALAPPDATA%\muse-gateway\gateway.log
rem  Este .bat NAO altera codigo, so ambiente e processo.
rem ============================================================
setlocal
set "GWPORT=18081"
if defined PORT set "GWPORT=%PORT%"
set "GWTASK=muse-gateway"
set "GWLOG=%LOCALAPPDATA%\muse-gateway\gateway.log"
set "KEYFILE=%~dp0gateway-api-key.txt"
if defined MUSE_STATE_DIR set "KEYFILE=%MUSE_STATE_DIR%\gateway-api-key.txt"
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%~dp0.venv\pyvenv.cfg" set "PY=%~dp0..\.venv\Scripts\python.exe"
if defined MUSE_GW_PYTHON set "PY=%MUSE_GW_PYTHON%"
title muse-gateway - gerenciador

:MENU
cls
echo ============================================================
echo   muse-gateway  (porta %GWPORT%)
echo ============================================================
echo   A) Assistente de instalacao e inicio - recomendado no primeiro uso
echo   1) Iniciar gateway (producao - tarefa agendada)
echo   2) Iniciar gateway (janela visivel, p/ testes)
echo   3) Parar gateway
echo   4) Status do gateway (healthz)
echo   5) Configuracoes (variaveis MUSE_*)
echo   6) Mostrar API key
echo   7) Regenerar API key (ATENCAO: quebra clientes ate atualizar)
echo   8) Ver log ao vivo
echo   9) (Re)instalar tarefa agendada
echo   10) Ajuda: variaveis MUSE_* disponiveis
echo   0) Sair
echo ============================================================
call :gwtask_state
echo.
set "OPT="
set /p OPT="Escolha: "
rem External profile: never change global user settings, keys or scheduled tasks.
if defined MUSE_EXTERNAL_INSTANCE for %%N in (1 3 5 7 8 9) do if "%OPT%"=="%%N" goto EXTERNAL_ONLY
if /i "%OPT%"=="A" goto ASSISTENTE
if "%OPT%"=="1" goto START_PROD
if "%OPT%"=="2" goto START_VIS
if "%OPT%"=="3" goto STOP
if "%OPT%"=="4" goto STATUS
if "%OPT%"=="5" goto CONF_MENU
if "%OPT%"=="6" goto SHOWKEY
if "%OPT%"=="7" goto REGENKEY
if "%OPT%"=="8" goto LOGLIVE
if "%OPT%"=="9" goto INSTALLTASK
if "%OPT%"=="10" goto HELP
if "%OPT%"=="0" goto FIM
goto MENU

:EXTERNAL_ONLY
echo Esta operacao global nao se aplica ao perfil externo. Consulte docs\estado-externo.md.
goto PAUSE_MENU

:ASSISTENTE
if not exist "%~dp0Muse.cmd" (
  echo [erro] Extraia tambem o Muse.cmd e scripts\muse_facil.py na pasta do projeto.
  goto PAUSE_MENU
)
call "%~dp0Muse.cmd"
goto MENU

:START_PROD
echo.
powershell -NoProfile -Command "if (-not (Get-ScheduledTask -TaskName '%GWTASK%' -ErrorAction SilentlyContinue)) { exit 1 }"
if errorlevel 1 echo [aviso] tarefa agendada "%GWTASK%" nao instalada. Abrindo o assistente...
if errorlevel 1 goto ASSISTENTE
echo [iniciar] subindo via tarefa agendada "%GWTASK%"...
powershell -NoProfile -Command "Start-ScheduledTask -TaskName '%GWTASK%' -ErrorAction Stop"
if errorlevel 1 goto PAUSE_MENU
call :wait_healthz
goto PAUSE_MENU

:START_VIS
echo.
if not exist "%PY%" (
  echo [erro] interpreter nao encontrado: "%PY%"
  echo        instale o venv ou ajuste a variavel PY dentro deste .bat
  goto PAUSE_MENU
)
echo [iniciar] janela visivel no porto %GWPORT% (feche a janela p/ parar)
start "muse-gateway manual" cmd /k "cd /d "%~dp0" && "%PY%" server.py --port %GWPORT%"
call :wait_healthz
goto PAUSE_MENU

:STOP
echo.
echo [parar] parando tarefa agendada do gateway...
powershell -NoProfile -Command "Stop-ScheduledTask -TaskName $env:GWTASK -ErrorAction SilentlyContinue; if (Get-NetTCPConnection -LocalPort ([int]$env:GWPORT) -State Listen -ErrorAction SilentlyContinue) { Write-Host 'Ainda ha um processo na porta. Se iniciou manualmente, feche a janela do gateway.' }"
goto PAUSE_MENU

:STATUS
echo.
call :healthz
goto PAUSE_MENU

:SHOWKEY
echo.
if not exist "%KEYFILE%" (
  echo [erro] arquivo de chave nao encontrado: "%KEYFILE%"
  goto PAUSE_MENU
)
echo API key do gateway (Bearer p/ x-api-key nos clientes):
echo.
type "%KEYFILE%"
echo.
echo.
echo Clientes que usam essa chave: OpenCode (MUSE_GATEWAY_API_KEY),
echo Codex (~\.codex\muse.config.toml), curl/bench (header Authorization).
goto PAUSE_MENU

:REGENKEY
echo.
echo ATENCAO: regenerar a chave quebra TODOS os clientes configurados
echo (OpenCode, Codex, scripts) ate voce atualizar a chave neles.
choice /m "Regenerar mesmo assim"
if errorlevel 2 goto PAUSE_MENU
powershell -NoProfile -Command "$ErrorActionPreference='Stop'; $bytes=New-Object byte[] 32; $rng=[Security.Cryptography.RandomNumberGenerator]::Create(); try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }; $k='o_'+[Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+','-').Replace('/','_'); Set-Content -LiteralPath $env:KEYFILE -Value $k -NoNewline -Encoding ascii; [Environment]::SetEnvironmentVariable('MUSE_GATEWAY_API_KEY',$k,'User')"
if errorlevel 1 goto PAUSE_MENU
echo [ok] gateway-api-key.txt e MUSE_GATEWAY_API_KEY (usuario) atualizados.
echo      Agora: reinicie o gateway (opcao 3 depois 1) e atualize os clientes.
goto PAUSE_MENU

:LOGLIVE
echo.
echo [log] %GWLOG% (Ctrl+C para sair; abrindo em nova janela)
start "muse-gateway log" powershell -NoProfile -Command "Get-Content -LiteralPath '%GWLOG%' -Tail 30 -Wait"
goto MENU

:INSTALLTASK
echo.
echo [tarefa] (re)instalando "%GWTASK%": trigger logon, RestartOnFailure 3x/1min,
echo          StartWhenAvailable, sem limite de execucao.
echo          Se falhar por permissao, rode este .bat como Administrador.
powershell -NoProfile -Command "$a = New-ScheduledTaskAction -Execute '%~dp0scripts\start_gateway.cmd' -WorkingDirectory '%~dp0'; $t = New-ScheduledTaskTrigger -AtLogOn; $s = New-ScheduledTaskSettingsSet -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Seconds 0); Register-ScheduledTask -TaskName '%GWTASK%' -Action $a -Trigger $t -Settings $s -Force | Out-Null; Write-Host '[tarefa] instalada/atualizada'"
goto PAUSE_MENU

:HELP
echo.
echo Variaveis MUSE_* que o gateway le (setx persiste no usuario):
echo.
echo   Pool / conexoes
echo     MUSE_MAX_CONNS      conexoes do pool (padrao 6; com subagentes
echo                         paralelos + standbys, 6 fica apertado)
echo     MUSE_PREWARM        0/1 pre-aquecer standbys (padrao 1)
echo     MUSE_PREWARM_N      quantas standby (padrao 2)
echo   Tempo
echo     MUSE_IDLE_CLOSE     fecha sessao ociosa apos Ns (padrao 900)
echo     MUSE_KEEPALIVE_S    renova sessao a cada Ns (padrao 600)
echo     MUSE_SSE_KEEPALIVE_S ping SSE em streams (padrao 15)
echo     MUSE_CHAT_TIMEOUT / MUSE_CHAT_IDLE / MUSE_INVOKE_TTL
echo                         timeouts internos do cliente muse
echo   Sessoes / estado
echo     MUSE_SESSION        auto (por conversa) ou fixed
echo     MUSE_STATE_DIR      onde ficam gateway-api-key.txt, sessions,
echo                         turns_journal, responses_store.db
echo     MUSE_RESPONSES_DB   caminho do SQLite (previous_response_id
echo                         persistente, sobrevive queda de energia)
echo     MUSE_TURNS_JOURNAL  "off" desliga o journal de turnos
echo   Comportamento do agente
echo     MUSE_AGENT_DISCIPLINE regras 1-10 no system prompt (padrao on)
echo     MUSE_TOOLS_LIST     NUNCA ligar em producao: listar tools no
echo                         prompt TRIGGA vies de recusa (documentado
echo                         em docs\agent-battery.md)
echo     MUSE_DEBUG_ROUTES   rotas de debug /diag
echo   Presenca pareada (node dedicado, leitura read-only)
echo     MUSE_PRESENCE       1 = liga (kill-switch: 0 + restart)
echo     MUSE_PRESENCE_ROOTS raizes permitidas separadas por ";" 
echo                         (padrao: C:\Users\<voce>\Downloads)
echo   Cliente muse (avancado)
echo     MUSE_COOKIES / MUSE_DEVICE_NAME
echo.
echo Como aplicar: opcao 5 - Configuracoes (usa setx). O valor novo vale
echo no PROXIMO restart do gateway; processos vivos mantem o antigo.
goto PAUSE_MENU

rem ------------------------------------------------------------
rem  SUBMENU DE CONFIGURACOES
rem ------------------------------------------------------------
:CONF_MENU
cls
echo ============================================================
echo   Configuracoes (setx = persiste no usuario)
echo ============================================================
call :getenv MUSE_MAX_CONNS V1
call :getenv MUSE_PRESENCE  V2
call :getenv MUSE_PRESENCE_ROOTS V3
call :getenv MUSE_AGENT_DISCIPLINE V4
call :getenv MUSE_TOOLS_LIST V5
call :getenv MUSE_TURNS_JOURNAL V6
call :getenv MUSE_IDLE_CLOSE V7
call :getenv MUSE_KEEPALIVE_S V8
call :getenv MUSE_DEBUG_ROUTES V9
call :getenv MUSE_PREWARM_N V10
call :getenv MUSE_RESPONSES_DB V11
echo   1) MUSE_MAX_CONNS          [%V1%] (padrao 6)  conexoes do pool
echo   2) MUSE_PREWARM_N          [%V10%] (padrao 2) standby pre-aquecidas
echo   3) MUSE_PRESENCE           [%V2%] (0/1)       presenca pareada
echo   4) MUSE_PRESENCE_ROOTS     [%V3%]             raizes de leitura
echo   5) MUSE_IDLE_CLOSE         [%V7%] (padrao 900) sessao ociosa
echo   6) MUSE_KEEPALIVE_S        [%V8%] (padrao 600) renovacao sessao
echo   7) MUSE_AGENT_DISCIPLINE   [%V4%] (0/1)       regras 1-10
echo   8) MUSE_TOOLS_LIST         [%V5%] !! NUNCA ligar (vies de recusa)
echo   9) MUSE_TURNS_JOURNAL      [%V6%] (off=desliga journal)
echo  10) MUSE_DEBUG_ROUTES       [%V9%] (0/1)       rotas /diag
echo  11) MUSE_RESPONSES_DB       [%V11%]            caminho do SQLite
echo   0) Voltar
echo.
echo   Presenca: raizes = pastas que conversas muse.ai podem LER
echo   (separe varias com ";"). Kill-switch: valor 0 na opcao 3.
echo ============================================================
set "COPT="
set /p COPT="Escolha: "
if "%COPT%"=="1" goto SET_MAXCONNS
if "%COPT%"=="2" goto SET_PREWARMN
if "%COPT%"=="3" goto SET_PRESENCE
if "%COPT%"=="4" goto SET_ROOTS
if "%COPT%"=="5" goto SET_IDLECLOSE
if "%COPT%"=="6" goto SET_KEEPALIVE
if "%COPT%"=="7" goto SET_DISCIPLINE
if "%COPT%"=="8" goto SET_TOOLSLIST
if "%COPT%"=="9" goto SET_JOURNAL
if "%COPT%"=="10" goto SET_DEBUG
if "%COPT%"=="11" goto SET_RESPDB
if "%COPT%"=="0" goto MENU
goto CONF_MENU

:SET_MAXCONNS
set "VAR=MUSE_MAX_CONNS"
call :ask_new_value "conexoes do pool (ex: 6 ou 8)"
goto APPLY_VALUE

:SET_PREWARMN
set "VAR=MUSE_PREWARM_N"
call :ask_new_value "standbys pre-aquecidas (ex: 2)"
goto APPLY_VALUE

:SET_PRESENCE
echo.
echo   1 = liga presenca pareada (conversas muse.ai podem ler pastas
echo       permitidas)    0 = kill-switch (desliga e para de registrar)
set "VAR=MUSE_PRESENCE"
call :ask_new_value "0 ou 1"
goto APPLY_VALUE

:SET_ROOTS
set "VAR=MUSE_PRESENCE_ROOTS"
call :ask_new_value "caminhos separados por ; (ex: C:\Users\andrey\Downloads;C:\Users\andrey\Documents)"
goto APPLY_VALUE

:SET_IDLECLOSE
set "VAR=MUSE_IDLE_CLOSE"
call :ask_new_value "segundos de ociosidade (ex: 900)"
goto APPLY_VALUE

:SET_KEEPALIVE
set "VAR=MUSE_KEEPALIVE_S"
call :ask_new_value "segundos entre renovacoes (ex: 600)"
goto APPLY_VALUE

:SET_DISCIPLINE
set "VAR=MUSE_AGENT_DISCIPLINE"
call :ask_new_value "0 ou 1 (1 = regras 1-10 no prompt)"
goto APPLY_VALUE

:SET_TOOLSLIST
echo.
echo !! AVISO: listar tools no system prompt TRIGGA o vies de recusa
echo !! (o modelo nega tool legitima). Documentado e testado:
echo !! nunca usar MUSE_TOOLS_LIST=1 em producao.
echo.
choice /m "Ainda assim configurar"
if errorlevel 2 goto CONF_MENU
set "VAR=MUSE_TOOLS_LIST"
call :ask_new_value "0 ou 1 (deixe vazio/0!)"
goto APPLY_VALUE

:SET_JOURNAL
set "VAR=MUSE_TURNS_JOURNAL"
call :ask_new_value "off para desligar, vazio/1 para ligar"
goto APPLY_VALUE

:SET_DEBUG
set "VAR=MUSE_DEBUG_ROUTES"
call :ask_new_value "0 ou 1 (rotas /diag)"
goto APPLY_VALUE

:SET_RESPDB
set "VAR=MUSE_RESPONSES_DB"
call :ask_new_value "caminho completo do .db (vazio = padrao do estado)"
goto APPLY_VALUE

:APPLY_VALUE
echo.
if "%NEWVAL%"=="" (
  echo [manter] valor atual mantido.
) else (
  setx %VAR% "%NEWVAL%" >nul
  echo [ok] %VAR%="%NEWVAL%" salvo no ambiente de usuario.
  echo      Vale no PROXIMO restart do gateway.
  choice /m "Reiniciar gateway agora"
  if not errorlevel 2 goto DO_RESTART
)
goto CONF_MENU

:DO_RESTART
powershell -NoProfile -Command "Stop-ScheduledTask -TaskName '%GWTASK%' -ErrorAction SilentlyContinue; Start-Sleep 3; Start-ScheduledTask -TaskName '%GWTASK%'"
timeout /t 8 /nobreak >nul
powershell -NoProfile -Command "Start-ScheduledTask -TaskName '%GWTASK%'"
call :wait_healthz
goto CONF_MENU

rem ------------------------------------------------------------
rem  HELPERS
rem ------------------------------------------------------------

rem :getenv NOME VARSAIDA - le valor PERSISTIDO (HKCU\Environment)
:getenv
set "%~2="
for /f "tokens=2*" %%A in ('reg query "HKCU\Environment" /v %~1 2^>nul ^| findstr /i "%~1"') do set "%~2=%%B"
goto :eof

rem :ask_new_value DESCRICAO -> NEWVAL
:ask_new_value
echo.
set "NEWVAL="
set /p NEWVAL="Novo valor (%~1) [enter mantem]: "
goto :eof

rem :healthz - consulta e imprime resumo
:healthz
powershell -NoProfile -Command "$k=(Get-Content -LiteralPath '%KEYFILE%' -Raw).Trim(); try { $j=(Invoke-WebRequest -Uri 'http://127.0.0.1:%GWPORT%/healthz' -Headers @{Authorization=('Bearer '+$k)} -UseBasicParsing -TimeoutSec 5).Content | ConvertFrom-Json; Write-Host ('GATEWAY UP  ok=' + $j.ok); Write-Host ('  pool=' + $j.pool.entries + '/' + $j.pool.max_conns + '  in_flight=' + $j.pool.in_flight + '  presence_invokes=' + $j.presence_invokes + '  presence_denied=' + $j.presence_denied) } catch { Write-Host 'GATEWAY DOWN ou inacessivel' }"
goto :eof

rem :wait_healthz - espera subir ate ~90s
:wait_healthz
echo [aguardando /healthz subir...]
powershell -NoProfile -Command "$k=(Get-Content -LiteralPath '%KEYFILE%' -Raw -ErrorAction SilentlyContinue); if ($k) { $k=$k.Trim() }; $up=$false; for ($i=0; $i -lt 45; $i++) { Start-Sleep 2; try { $null = Invoke-WebRequest -Uri 'http://127.0.0.1:%GWPORT%/healthz' -Headers @{Authorization=('Bearer '+$k)} -UseBasicParsing -TimeoutSec 5; $up=$true; break } catch {} }; if ($up) { Write-Host '[ok] gateway UP' } else { Write-Host '[falhou] gateway nao subiu em 90s - veja %GWLOG%' }"
goto :eof

:gwtask_state
powershell -NoProfile -Command "try { $t = Get-ScheduledTask -TaskName '%GWTASK%' -ErrorAction Stop; $i = Get-ScheduledTaskInfo -TaskName '%GWTASK%'; Write-Host ('tarefa "' + $t.TaskName + '": ' + $t.State + '  (ultima saida: 0x' + '{0:X}' -f $i.LastTaskResult + ')') } catch { Write-Host 'tarefa agendada: nao instalada' }"
goto :eof

:PAUSE_MENU
echo.
pause
goto MENU

:FIM
endlocal
