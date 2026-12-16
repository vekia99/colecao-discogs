# Minha Coleção — Vinil & CD

App de celular (PWA) para a sua coleção de discos do [Discogs](https://www.discogs.com).
Com ele você consulta por artista, álbum e música, vê a ficha técnica e a capa, e
**registra o que ouviu**: quantas faixas e quantas horas a agulha do toca-discos
(vinil) e o laser do CD player já tocaram, e quais álbuns, faixas e artistas são
os mais ouvidos. Também funciona no navegador do computador, para consultar e
corrigir dados.

- Tela em retrato, sem rolagem de página: tudo abre em janelas.
- Topbar sempre visível: horas de agulha, horas de laser, faixas ouvidas e horas totais.
- "✔ Ouvi" em cada faixa, ou num lado (A/B) ou no disco inteiro de uma vez.
- Estatísticas e rankings de álbuns, faixas e artistas (numa coletânea, conta o
  artista da faixa).
- Controle de desgaste da agulha e do laser, com histórico de trocas.
- Edição completa de álbum e de faixa (créditos, compositores, cópias) pelo app
  ou por planilha CSV. **As suas correções sobrevivem** a cada nova importação do
  Discogs, e **o histórico de audição nunca é perdido**.

O app é de uso pessoal, para um usuário só, e **não tem login**. Rode-o na sua
máquina ou numa rede privada (ex.: Tailscale), nunca exposto na internet aberta.

## Organização

```
backend/
  db/          schema SQL, aplicado em ordem toda vez que a API sobe:
               001_discogs (coleção), 002_audicao (execuções, agulha, laser, views), 003_correcoes
  common/      conexão com o Postgres e correções manuais (corrections.py)
  importer/    importa a coleção do Discogs, copia entre bancos, exporta/importa planilha
  app/         API FastAPI; em produção serve também o frontend buildado
  tests/       testes (pytest) contra um banco descartável
frontend/      React + TypeScript + Vite, PWA (vite-plugin-pwa)
  src/styles/tokens.css   única fonte de cores, espaçamentos e fontes
scripts/baixar_planilha_discogs.sh   planilha CSV direto do Discogs
abrir_app.sh         sobe API + frontend nesta máquina e abre o navegador
instalar_celular.sh  serve o app ao celular pelo Tailscale, para instalar
Dockerfile           imagem única (frontend + API)
docker-compose.yml   Postgres de desenvolvimento (5432) e de testes (5433)
```

A arquitetura e as regras que o código precisa manter estão no
[`CLAUDE.md`](CLAUDE.md), escrito para pessoas e para assistentes de IA.

## Instalação

Requisitos: Python 3.9+, Node 20+, PostgreSQL 14+ (ou Docker) e uma conta no
Discogs com a sua coleção cadastrada.

```bash
git clone <este repositório> && cd <pasta>

# 1. Banco de dados (com Docker; ou use um Postgres seu e ajuste o DATABASE_URL)
docker compose up -d db

# 2. Configuração
cp .env.example .env
#    preencha DISCOGS_TOKEN (gere em https://www.discogs.com/settings/developers)
#    e DISCOGS_USERNAME (o seu usuário no Discogs)

# 3. Dependências
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
(cd frontend && npm install)

# 4. Importar a sua coleção do Discogs (o schema é criado na hora)
.venv/bin/python backend/importer/import_collection.py

# 5. Abrir o app
./abrir_app.sh
```

A importação respeita o limite da API do Discogs (cerca de 60 requisições por
minuto), então a primeira leva uns 10 s por álbum. Se ela cair no meio, rode de
novo: os álbuns já importados são pulados.

## Instalar no celular

O app é um PWA, então não há `.apk`: o "instalador" é o próprio site, aberto por
HTTPS. O jeito mais simples é usar o [Tailscale](https://tailscale.com) (gratuito
para uso pessoal), instalado no computador e no celular. No painel do Tailscale,
ative antes *DNS → HTTPS Certificates*. Depois rode:

```bash
./instalar_celular.sh
```

O script builda o app, sobe o servidor e o publica **só na sua rede Tailscale**,
em `https://<seu-computador>.<sua-tailnet>.ts.net:8443`. No celular:

- **Android (Chrome)**: abra a URL → menu ⋮ → **Instalar app**.
- **iPhone (Safari)**: abra a URL → Compartilhar → **Adicionar à Tela de Início**.

O app instalado só abre enquanto o script estiver rodando. Para deixá-lo sempre
disponível, rode o servidor num computador que fica ligado (um Raspberry Pi, por
exemplo):

```bash
cd frontend && npm run build && cd ..
FRONTEND_DIST=frontend/dist .venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 5060
tailscale serve --bg --https=8443 http://127.0.0.1:5060
```

Outra opção é a imagem Docker: `docker build -t colecao .` e
`docker run -e DATABASE_URL=... -p 8000:8000 colecao`. No servidor, ponha
`PRODUCAO=1` no `.env`. Isso bloqueia a importação do Discogs pelo app, para o
token do Discogs ficar só no seu computador.

## Atualizar a coleção

```bash
.venv/bin/python backend/importer/import_collection.py            # só os álbuns novos
.venv/bin/python backend/importer/import_collection.py --refresh  # baixa e regrava tudo
```

Pode rodar quantas vezes quiser, porque **o histórico de audição nunca é
perdido**. As faixas mantêm o id, e uma faixa que sumiu do Discogs mas tem
execuções registradas continua no banco. Se um `--refresh` cair, use
`--retomar-desde "AAAA-MM-DD HH:MM"` para pular o que já foi regravado. Quando o
app roda no seu computador, dá para disparar a atualização também por ele.

Se o app roda num servidor, importe no computador e leve os dados para lá sem
consultar o Discogs de novo:

```bash
DESTINO_DATABASE_URL=postgresql://usuario@servidor/banco .venv/bin/python backend/importer/import_from_db.py
```

## Corrigir dados

O que você corrige (ano que faltava, gênero, título de faixa, créditos, estado da
cópia…) fica numa tabela própria, `corrections`, que é reaplicada por cima dos
dados do Discogs a cada importação. Há dois jeitos de corrigir:

- **No app**: ✏️ na topbar ou "✏️ Editar" no álbum; para uma faixa, toque nela e
  depois em "✏️ Editar faixa". Só o que você muda vira correção, e
  "↩︎ Voltar aos dados do Discogs" desfaz.
- **Por planilha** (CSV com separador `;`, uma linha por faixa, qualquer coluna):

  ```bash
  .venv/bin/python backend/importer/exportar_planilha.py --saida colecao.csv   # 1. exporta
  # 2. edite no LibreOffice/Excel e salve como CSV (separador ";", UTF-8)
  .venv/bin/python backend/importer/importar_planilha.py colecao.csv            # 3. mostra o que mudou
  .venv/bin/python backend/importer/importar_planilha.py colecao.csv --aplicar  # 4. grava
  ```

  Sempre exporte uma planilha nova antes de editar. As colunas calculadas
  (`duracao_seg`, `compositores`) e os dados da comunidade são só leitura, e
  `--colunas a,b` limita a importação a algumas colunas.
  `./scripts/baixar_planilha_discogs.sh` gera a mesma planilha direto do Discogs,
  sem as suas correções; ao importar essa planilha, as correções são mantidas.

## Registrar o que ouviu

Não há como detectar eletronicamente o fim de uma faixa no toca-discos. Depois de
ouvir, toque em **"✔ Ouvi"** na faixa (ou em "Ouvi o lado A", "Ouvi o LP
inteiro"). Se o álbum está cadastrado como vinil, conta na agulha; se é CD, conta
no laser. Se errar, apague o registro em Estatísticas → Histórico.

## Testes

```bash
.venv/bin/pip install -r backend/requirements-dev.txt
docker compose up -d db-test        # banco descartável na porta 5433
.venv/bin/pytest backend/tests
```

Os testes **apagam tudo** no banco de testes. Com outro Postgres, aponte
`TEST_DATABASE_URL` para um banco vazio criado só para isso. Os testes não
precisam de token nem de internet, porque usam um Discogs falso. Entre outras
coisas, eles conferem que reimportar nunca perde histórico de audição nem
correções.

## Desenvolvimento

`./abrir_app.sh` sobe a API (`uvicorn --reload`, porta 8000) e o Vite (porta 5173,
com proxy de `/api` para a API). Para testar no celular na mesma rede Wi-Fi, use
o endereço `Network: http://192.168.x.x:5173` que o Vite grava em
`logs/frontend.log`. Sem HTTPS o app abre, mas não pode ser instalado.

A API pode ser consultada direto (`http://localhost:8000/api/...`), e o banco por
qualquer cliente Postgres.

## Licença

[MIT](LICENSE).
