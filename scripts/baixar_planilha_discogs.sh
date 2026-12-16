#!/usr/bin/env bash
# Baixa a coleção DIRETO do Discogs e gera a planilha (CSV, uma linha por
# faixa), com o script backend/importer/discogs_colecao.py.
#
# Essa planilha tem só os dados do Discogs — SEM as suas correções. Pra
# editar e importar de volta, prefira a planilha exportada do banco
# (backend/importer/exportar_planilha.py), que já tem as correções. Se mesmo
# assim importar esta, a importação mantém suas correções (ver
# importar_planilha.py, --voltar-ao-discogs).
#
# Uso:
#   ./scripts/baixar_planilha_discogs.sh                      # grava em ~/Downloads/discogs_colecao.csv
#   ./scripts/baixar_planilha_discogs.sh ~/Downloads/x.csv    # outro arquivo
# O token vem do DISCOGS_TOKEN do .env (por variável de ambiente, nunca na
# linha de comando). Cada disco baixado fica em .discogs_cache/ (fora do
# git): rodar de novo só baixa discos novos; o script nunca sobrescreve um
# CSV existente (cria outro com data e hora no nome).
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  echo "erro: .env não encontrado. Rode primeiro: cp .env.example .env (e preencha DISCOGS_TOKEN)"
  exit 1
fi
set -a; source .env; set +a

python_bin=python3
[ -x .venv/bin/python ] && python_bin=.venv/bin/python

saida="${1:-$HOME/Downloads/discogs_colecao.csv}"
"$python_bin" backend/importer/discogs_colecao.py --ano-original --cache .discogs_cache --saida "$saida" "${@:2}"
