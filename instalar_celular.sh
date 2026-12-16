#!/usr/bin/env bash
# Instala o app no smartphone, como PWA, servido por esta máquina pela rede
# Tailscale (https://tailscale.com, gratuito para uso pessoal):
#
#   1. builda o frontend;
#   2. sobe a API + o build num processo só (uvicorn em 127.0.0.1:5070),
#      lendo o banco do DATABASE_URL do .env;
#   3. publica esse processo SÓ na sua tailnet, com HTTPS (tailscale serve):
#      https://<esta-maquina>.<sua-tailnet>.ts.net:8443
#      O HTTPS é o que permite ao celular instalar o app de verdade (service
#      worker); por http://192.168.x.x o Android só cria um atalho.
#   4. mostra a URL (e um QR code, se o qrencode estiver instalado) e o passo a
#      passo da instalação.
#
# Ctrl+C desliga tudo (o uvicorn e o tailscale serve da porta HTTPS).
#
# Requisitos: Tailscale ligado nesta máquina e no celular, com "HTTPS
# Certificates" ativado no painel da tailnet (DNS → HTTPS Certificates). No
# Linux, o `tailscale serve` pode exigir sudo ou `tailscale set --operator=$USER`.
#
# O app instalado só abre enquanto este script estiver rodando. Para deixar
# o app sempre no ar, rode o mesmo esquema num computador que fica ligado
# (ex.: um Raspberry Pi) como serviço do sistema.
#
# Uso:  ./instalar_celular.sh
# Variáveis opcionais: PORTA_HTTPS (padrão 8443), PWA_NAME, PWA_SHORT_NAME.
set -euo pipefail
cd "$(dirname "$0")"

PORTA_LOCAL=5070
PORTA_HTTPS="${PORTA_HTTPS:-8443}"
export PWA_SHORT_NAME="${PWA_SHORT_NAME:-Minha Coleção}"
export PWA_NAME="${PWA_NAME:-Minha Coleção — Vinil & CD}"

# --- Conferências -----------------------------------------------------------
[ -d .venv ] || { echo "erro: .venv não encontrado. Rode: python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt"; exit 1; }
[ -f .env ] || { echo "erro: .env não encontrado (cp .env.example .env e preencha)."; exit 1; }
[ -d frontend/node_modules ] || { echo "erro: rode antes: (cd frontend && npm install)"; exit 1; }
command -v tailscale >/dev/null || { echo "erro: comando tailscale não encontrado (instale o Tailscale: https://tailscale.com/download)."; exit 1; }

estado="$(tailscale status --json 2>/dev/null | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("BackendState",""))' || true)"
if [ "$estado" != "Running" ]; then
  echo "erro: o Tailscale desta máquina não está ligado (estado: ${estado:-desconhecido}). Ligue e rode de novo."
  exit 1
fi
HOST="$(tailscale status --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')"
URL="https://$HOST:$PORTA_HTTPS"

if lsof -nP -iTCP:$PORTA_LOCAL -sTCP:LISTEN >/dev/null 2>&1; then
  echo "erro: a porta $PORTA_LOCAL já está em uso (outro instalar_celular.sh aberto?):"
  lsof -nP -iTCP:$PORTA_LOCAL -sTCP:LISTEN
  exit 1
fi
if tailscale serve status 2>/dev/null | grep -q ":$PORTA_HTTPS"; then
  echo "erro: o tailscale serve já usa a porta $PORTA_HTTPS nesta máquina (use outra: PORTA_HTTPS=8444 $0):"
  tailscale serve status
  echo "Para liberar: tailscale serve --https=$PORTA_HTTPS off"
  exit 1
fi

# --- Build -------------------------------------------------------------------
mkdir -p logs
echo "Buildando o frontend como \"$PWA_SHORT_NAME\" (log: logs/instalar_celular_build.log)..."
if ! npm --prefix frontend run build >logs/instalar_celular_build.log 2>&1; then
  echo "erro: o build falhou. Últimas linhas:"
  tail -20 logs/instalar_celular_build.log
  exit 1
fi

# --- Servidor + Tailscale ----------------------------------------------------
pid=""
done=""
cleanup() {
  [ -n "$done" ] && return
  done=1
  echo
  echo "Encerrando..."
  tailscale serve --https=$PORTA_HTTPS off >/dev/null 2>&1 || true
  [ -n "$pid" ] && kill "$pid" >/dev/null 2>&1 || true
  wait >/dev/null 2>&1 || true
  echo "Desligado: o app do celular só volta a abrir com este script rodando."
}
trap cleanup EXIT INT TERM

echo "Subindo o app em 127.0.0.1:$PORTA_LOCAL (log: logs/instalar_celular_api.log)..."
set -a; source .env; set +a
FRONTEND_DIST="$PWD/frontend/dist" .venv/bin/uvicorn backend.app.main:app \
  --host 127.0.0.1 --port $PORTA_LOCAL >logs/instalar_celular_api.log 2>&1 &
pid=$!

for _ in $(seq 1 30); do
  curl -sf "http://127.0.0.1:$PORTA_LOCAL/api/health" >/dev/null 2>&1 && break
  kill -0 "$pid" 2>/dev/null || { echo "erro: a API não subiu:"; tail -20 logs/instalar_celular_api.log; exit 1; }
  sleep 1
done
curl -sf "http://127.0.0.1:$PORTA_LOCAL/api/health" >/dev/null || { echo "erro: a API não respondeu em 30 s."; exit 1; }

echo "Publicando só na rede Tailscale: $URL"
tailscale serve --bg --https=$PORTA_HTTPS "http://127.0.0.1:$PORTA_LOCAL" >/dev/null

# O certificado HTTPS do Tailscale pode levar alguns segundos na primeira vez.
ok=""
for _ in $(seq 1 30); do
  if curl -sf --max-time 5 "$URL/api/health" >/dev/null 2>&1; then ok=1; break; fi
  sleep 2
done
if [ -z "$ok" ]; then
  echo "AVISO: $URL ainda não respondeu daqui (certificado sendo emitido?). Tente abrir no celular mesmo assim."
else
  echo "OK: $URL responde (API e app)."
fi

# --- Instruções --------------------------------------------------------------
echo
if command -v qrencode >/dev/null; then
  qrencode -t ansiutf8 "$URL"
else
  echo "(para mostrar um QR code aqui: brew install qrencode)"
fi
cat <<EOF

Abra no celular (com o Tailscale LIGADO no celular):

    $URL

Android (Chrome):  menu ⋮  →  "Instalar app"  →  Instalar
iPhone (Safari):   Compartilhar  →  "Adicionar à Tela de Início"

O ícone se chama "$PWA_SHORT_NAME". Grava no banco do DATABASE_URL do .env.
O app instalado só abre enquanto este script estiver rodando.

Ctrl+C encerra.
EOF

wait "$pid"
