#!/usr/bin/env bash
# Sobe o app nesta máquina (API em :8000 + frontend Vite em :5173) e abre o
# navegador. Ctrl+C encerra os dois.
#
# Se já houver um servidor local rodando, ele é REINICIADO, para garantir que
# roda o código atual (um servidor antigo mostraria a versão anterior do app).
#
# Uso:  ./abrir_app.sh
set -euo pipefail
cd "$(dirname "$0")"

FRONTEND_URL="http://localhost:5173"
API_HEALTH_URL="http://localhost:8000/api/health"

if [ $# -gt 0 ] && [ "$1" != "--dev" ]; then   # --dev aceito por compatibilidade
  echo "uso: $0   (sem parâmetros)"
  exit 1
fi

# Abre o navegador (macOS: open; Linux: xdg-open).
abrir_navegador() {
  if command -v open >/dev/null; then open "$1"
  elif command -v xdg-open >/dev/null; then xdg-open "$1" >/dev/null 2>&1 &
  else echo "Abra no navegador: $1"; fi
}

parar_servidor_local() {
  pkill -f "uvicorn backend.app.main:app" >/dev/null 2>&1 || true
  pkill -f "frontend/node_modules/.bin/vite" >/dev/null 2>&1 || true
}

portas_ocupadas() {
  lsof -nP -iTCP:8000 -iTCP:5173 -sTCP:LISTEN >/dev/null 2>&1
}

# Servidor já rodando (aberto antes, em outro terminal) pode estar com
# código antigo — reaproveitar mostraria a versão anterior do app. Sempre
# reinicia, pra garantir que o que abre é o código atual deste diretório.
if portas_ocupadas; then
  echo "Servidor local já estava rodando (pode estar com código antigo) — reiniciando..."
  parar_servidor_local
  for _ in $(seq 1 10); do
    portas_ocupadas || break
    sleep 1
  done
  if portas_ocupadas; then
    echo "erro: as portas 8000/5173 continuam ocupadas por outro programa:"
    lsof -nP -iTCP:8000 -iTCP:5173 -sTCP:LISTEN || true
    exit 1
  fi
fi

echo "Subindo o servidor local neste terminal..."

if [ ! -d .venv ]; then
  echo "erro: .venv não encontrado. Rode primeiro:"
  echo "  python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt"
  exit 1
fi

if [ ! -f .env ]; then
  echo "erro: .env não encontrado. Rode primeiro: cp .env.example .env (e preencha)"
  exit 1
fi

if [ ! -d frontend/node_modules ]; then
  echo "erro: frontend/node_modules não encontrado. Rode primeiro: (cd frontend && npm install)"
  exit 1
fi

mkdir -p logs

# Mata os dois processos ao sair, com Ctrl+C ou qualquer erro. Roda só uma
# vez (guarda "done", porque TERM/INT disparam o trap e, ao sair, o EXIT
# dispara de novo).
pids=()
done=""
cleanup() {
  [ -n "$done" ] && return
  done=1
  echo
  echo "Encerrando..."
  for pid in "${pids[@]}"; do
    kill "$pid" >/dev/null 2>&1 || true
  done
  # kill acima só derruba os processos guardados em $pids diretamente; se
  # algum deles tiver criado um filho próprio que sobreviva ao pai (ex.: um
  # wrapper que não repassa o sinal), garante que a porta não fica presa.
  sleep 1
  parar_servidor_local
  wait >/dev/null 2>&1 || true
}
trap cleanup EXIT INT TERM

echo "Subindo API em http://localhost:8000 (log: logs/api.log)..."
set -a; source .env; set +a
.venv/bin/uvicorn backend.app.main:app --reload --port 8000 >logs/api.log 2>&1 &
pids+=($!)

echo "Subindo frontend em http://localhost:5173 (log: logs/frontend.log)..."
# Sem subshell (cd frontend && ...): assim $! é o PID do próprio processo
# do Vite, não o de um wrapper cujo filho sobreviveria ao kill.
npm --prefix frontend run dev >logs/frontend.log 2>&1 &
pids+=($!)

echo
echo "Aguardando a API responder em /api/health..."
for _ in $(seq 1 30); do
  if curl -sf "$API_HEALTH_URL" >/dev/null 2>&1; then
    echo "API no ar."
    break
  fi
  sleep 1
done

echo "Abrindo $FRONTEND_URL..."
abrir_navegador "$FRONTEND_URL"

cat <<EOF

Pronto:
  API:       http://localhost:8000/api/health
  Frontend:  $FRONTEND_URL

Ctrl+C encerra os dois. Logs em logs/api.log e logs/frontend.log.
EOF

wait
