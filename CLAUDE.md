# CLAUDE.md — guia do projeto para pessoas e assistentes de IA

Leia antes de mudar o código. Aqui ficam o objetivo e as regras que o código
precisa manter; o README explica como instalar e usar.

## Objetivo

App de smartphone para a coleção de discos do Discogs:

- escolher por artista, álbum e música;
- contar as faixas ouvidas e as horas tocadas pela **agulha** (vinil) e pelo
  **laser** (CD), além das horas totais;
- saber os álbuns, faixas e artistas mais tocados;
- ver o álbum com capa, artista principal, participantes e o papel de cada um;
- consultar e corrigir os dados também pelo desktop;
- atualizar a coleção a partir do Discogs **sem nunca perder o histórico de
  audição** nem as correções feitas à mão.

Requisitos de tela: **só retrato**; a página nunca rola nem desliza em nenhuma
direção, e tudo abre em janelas. A topbar mostra sempre horas de agulha, horas
de laser, faixas ouvidas e horas totais.

## Arquitetura

- **Backend**: Python + FastAPI + psycopg2, SQL direto (sem ORM).
  O schema está em três arquivos, aplicados em ordem a cada subida da API:
  `backend/db/001_discogs.sql` (coleção), `002_audicao.sql` (execuções,
  agulha, laser e views) e `003_correcoes.sql`. Tudo precisa ser idempotente
  (`IF NOT EXISTS`, `CREATE OR REPLACE`). Para mudar o schema, edite o arquivo
  do assunto: tabela nova = `CREATE TABLE IF NOT EXISTS`; coluna nova em tabela
  que já existe = `ALTER TABLE … ADD COLUMN IF NOT EXISTS` (o `CREATE TABLE`
  não altera bancos já instalados); `CREATE OR REPLACE VIEW` só aceita coluna
  nova no fim da view.
- **Frontend**: React + TypeScript + Vite, sem router e sem biblioteca de
  estado. O app é um shell fixo com abas e janelas (`components/Modal.tsx`) em
  memória, não páginas com URL.
- **Um processo só em produção**: o FastAPI serve `/api/*` e o build do frontend
  (`FRONTEND_DIST`). Em desenvolvimento, o Vite (5173) faz proxy de `/api` para a
  API (8000). As chamadas do frontend são sempre relativas.
- **PWA** (`vite-plugin-pwa`): o service worker só guarda arquivos estáticos;
  `/api/*` nunca é cacheado (os números mudam a cada execução registrada).
- Sem login: app pessoal, para rede privada.

## Por que a reimportação nunca perde histórico de audição

É a regra mais importante do projeto.

1. O histórico fica em `play_events` (`002_audicao.sql`), separado das
   tabelas do Discogs (`001_discogs.sql`). O importador nunca toca nele.
2. `play_events.track_id` → `tracks(id)` com `ON DELETE RESTRICT`: o banco
   recusa apagar uma faixa que tem histórico.
3. O importador **nunca apaga e recria faixas**. `match_existing_tracks()`
   (`import_collection.py`) casa as faixas do Discogs com as existentes por
   posição (A1, B2…) e depois por título, e faz UPDATE mantendo `tracks.id`.
   `sort_order` é só ordem de exibição.
4. Faixa que sumiu do Discogs só é apagada se não tiver `play_events` nem
   correção; senão fica órfã, com aviso no log.
5. Cada `play_event` guarda um snapshot de `media_type` e `duration_seconds` no
   momento do registro; mudar o formato do álbum depois não altera o passado.

Isso é coberto por `backend/tests/test_import_collection.py`. Não mude o
importador sem rodar os testes.

## Correções manuais

- Tabela `corrections (entity, entity_id, field, value JSONB, source)`, com
  `entity` ∈ release/track/copy, **sem FK** de propósito. O importador nunca a
  apaga e, depois de regravar cada álbum/cópia, reaplica as correções
  (`backend/common/corrections.py`: `apply_release()`/`apply_copy()`).
- As tabelas do Discogs guardam sempre o **valor efetivo** (Discogs + correção),
  então as consultas da API não precisam saber de correções. O original do
  Discogs fica em `releases.raw_json`.
- "Voltar aos dados do Discogs" apaga as correções e regrava o álbum a partir do
  `raw_json` com a mesma `import_release()`, então ids e histórico ficam intactos.
- Álbum cadastrado à mão recebe **id negativo** (o Discogs só usa positivos);
  o importador nunca o sobrescreve nem apaga.

## Tela de cadastro/edição

API em `backend/app/routers/editor.py` (`/api/editor`). Salvar grava o álbum
inteiro numa transação. Num álbum do Discogs, só os campos que mudaram viram
correção (`""` e `None` contam como iguais). Faixas são atualizadas por
`tracks.id`; faixa nova entra no fim. Excluir faixa ou álbum com `play_events`
é recusado (409).

## Planilha

`backend/importer/discogs_colecao.py` gera a planilha (uma linha por faixa)
direto da API do Discogs. `planilha.py` **importa as funções de formatação
desse script** para remontar a mesma planilha a partir do banco: não duplique
nem "melhore" essas funções, porque a comparação célula a célula depende de as
duas saídas serem idênticas. `importar_planilha.py` grava como correção
(`source='csv'`) só o que difere. Colunas calculadas (`duracao_seg`,
`compositores`) são só leitura, para a mesma planilha importada duas vezes não
desfazer edições.

## Ficha técnica e artista da faixa

Créditos do Discogs: do disco inteiro, do disco com faixas indicadas
(`extraartists.tracks`, ex.: "1, 7", "A") e da própria faixa (`track_artists`).
A ficha de uma faixa = créditos da obra (index pai) + próprios + os do disco
que a indicam (`backend/app/utils/credits.py`). No ranking de artistas, cada
execução conta para o artista principal da faixa; senão, da obra; senão, do
álbum (view `v_play_artists`, em `002_audicao.sql`).

## Registrar execução

Não há como detectar o fim de uma faixa no toca-discos: o usuário toca em
"✔ Ouvi" depois de ouvir. Lado/disco inteiro usa `POST /api/plays/batch`, numa
transação só, com um `play_event` por faixa. Só faixas `type_ = 'track'` (não
heading/index). Nada fica pendente no aparelho; fechar o app é seguro.

## Segurança

- O `DISCOGS_TOKEN` fica só no `.env` do computador. Com `PRODUCAO=1` no
  ambiente, a API recusa a importação pelo app (`admin.py`).
- Nunca passe URL de banco com senha como argumento de linha de comando
  (aparece em `ps`); use variável de ambiente ou arquivo.
- `.env`, `dados/` (planilhas pessoais) e `.discogs_cache/` ficam fora do git.

## Convenções

- **CSS global**: `frontend/src/styles/tokens.css` é a única fonte de cor,
  fonte, espaçamento, raio, sombra e z-index; componentes usam só `var(--…)`.
  `layout.css` e os `.form-*` são utilitários compartilhados entre telas.
- Página fixa: `.app-shell` tem `100dvh` e `overflow: hidden`, o `<body>` é
  `position: fixed`; só o conteúdo interno (`.app-content`) e o corpo das
  janelas rolam. Paisagem mostra um aviso para girar o aparelho (CSS,
  `OrientationGuard`), e o manifest declara `orientation: portrait`.
- Código e comentários em português, estruturado para manutenção por pessoas e
  por IA: funções pequenas, SQL legível, sem dependência desnecessária.
- Testes: `.venv/bin/pytest backend/tests` contra um banco descartável
  (`TEST_DATABASE_URL`, padrão o `db-test` do docker-compose na porta 5433).
  Toda mudança no importador, nas correções ou no registro de execução vem com
  teste.
