#!/usr/bin/env bash
set -euo pipefail
umask 077

fail() { printf 'Erro: %s\n' "$*" >&2; exit 1; }
usage() {
    cat <<'HELP'
Uso: bash install.sh [--cookies ARQUIVO] [--start] [--rtc]
  --cookies  Caminho do arquivo Netscape da sua sessão (sem copiar).
  --start    Inicia em primeiro plano, em 127.0.0.1:18081.
  --rtc      Instala também as dependências opcionais de voz nativa.
Depois: ~/.local/bin/muse-gateway
HELP
}

start=0
rtc=0
cookies=
while (($#)); do
    case "$1" in
        -h|--help) usage; exit 0 ;;
        --start) start=1 ;;
        --rtc) rtc=1 ;;
        --cookies)
            [[ -n ${2:-} ]] || fail 'Informe um arquivo após --cookies.'
            cookies=$2
            shift ;;
        *) usage >&2; exit 2 ;;
    esac
    shift
done

(( EUID != 0 )) || fail 'Execute como usuário comum, sem sudo.'
[[ ${HOME:-} == /* ]] || fail 'HOME precisa ser um caminho absoluto.'
src=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
[[ -f $src/server.py && -f $src/muse/__init__.py && -f $src/requirements.txt ]] ||
    fail 'Extraia install.sh junto com o código do Muse Gateway.'
base=$HOME/.local/share/muse-gateway
state=$HOME/.local/state/muse-gateway
bin=$HOME/.local/bin
launcher=$bin/muse-gateway
config=$HOME/.config/muse-gateway
venv=$base/venv
if [[ -e $launcher || -L $launcher ]]; then
    [[ -f $launcher && ! -L $launcher ]] && grep -Fxq '# Muse Gateway user launcher' "$launcher" ||
        fail 'Já existe outro programa em ~/.local/bin/muse-gateway.'
fi
if [[ -n $cookies ]]; then
    [[ $cookies != *$'\n'* && -f $cookies && -r $cookies && -s $cookies ]] ||
        fail 'Arquivo de cookies vazio, ausente ou sem leitura.'
    cookies=$(realpath -- "$cookies")
    [[ -O $cookies ]] || fail 'Use um arquivo de cookies do seu usuário.'
    chmod 600 -- "$cookies"
fi

python=${PYTHON:-python3}
"$python" -I -c 'import sys, venv; sys.exit(sys.version_info < (3,11))' ||
    fail 'Instale Python 3.11+ com venv. Debian/Ubuntu: sudo apt install python3 python3-venv'
mkdir -p -- "$bin" "$base" "$state" "$config"
chmod 700 -- "$base" "$state" "$config"
if [[ ! -x $venv/bin/python ]]; then
    "$python" -I -m venv "$venv" ||
        fail 'Falha ao criar o ambiente. Debian/Ubuntu: sudo apt install python3-venv'
fi
deps=(-r "$src/requirements.txt")
if ((rtc)); then deps+=(-r "$src/requirements-rtc.txt"); fi
"$venv/bin/python" -m pip install --disable-pip-version-check "${deps[@]}"
"$venv/bin/python" -m pip check

tmp=$(mktemp -d "$base/setup.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
if [[ -n $cookies ]]; then
    printf '%s\n' "$cookies" > "$tmp/cookies.path"
    mv -fT -- "$tmp/cookies.path" "$config/cookies.path"
fi
{
    printf '%s\n' '#!/usr/bin/env bash' '# Muse Gateway user launcher' 'set -euo pipefail' 'umask 077'
    printf 'src=%q\n' "$src"
    cat <<'RUN'
config=$HOME/.config/muse-gateway
export MUSE_STATE_DIR=${MUSE_STATE_DIR:-"$HOME/.local/state/muse-gateway"}
cookies=${MUSE_COOKIES:-}
if [[ -z $cookies && -f $config/cookies.path ]]; then
    IFS= read -r cookies < "$config/cookies.path"
fi
cookies=${cookies:-"$config/cookies-muse.txt"}
if [[ ! -f $cookies || ! -s $cookies || ! -r $cookies ]]; then
    echo 'Configure os cookies com bash install.sh --cookies ARQUIVO.' >&2
    exit 1
fi
cookies=$(realpath -- "$cookies")
if [[ ! -O $cookies || $(stat -c '%a' -- "$cookies") != 600 ]]; then
    echo 'Use um arquivo de cookies próprio com permissão 600.' >&2
    exit 1
fi
cd -- "$src"
exec "$HOME/.local/share/muse-gateway/venv/bin/python" -B -u server.py \
    --cookies "$cookies" --host 127.0.0.1 --port "${PORT:-18081}" > >(cat)
RUN
} > "$tmp/launcher"
chmod 700 "$tmp/launcher"
mv -fT -- "$tmp/launcher" "$launcher"
rm -rf -- "$tmp"
trap - EXIT
printf 'Instalado. Para iniciar: ~/.local/bin/muse-gateway\nMantenha a pasta do projeto no lugar.\n'
if ((start)); then exec "$launcher"; fi
