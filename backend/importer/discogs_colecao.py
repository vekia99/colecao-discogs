#!/usr/bin/env python3
"""
discogs_colecao.py - baixa todos os dados da sua coleção do Discogs e gera
um CSV com UMA LINHA POR FAIXA, pronto para abrir no LibreOffice Calc.

Não precisa instalar nada: usa só a biblioteca padrão do Python 3.

USO
    python3 discogs_colecao.py --token SEU_TOKEN
  ou
    export DISCOGS_TOKEN=SEU_TOKEN
    python3 discogs_colecao.py

Gere o token em: https://www.discogs.com/settings/developers  ("Generate new token")

OPÇÕES ÚTEIS
    --limite 5        processa só os 5 primeiros discos (para testar)
    --ano-original    busca também o ano do lançamento original (master);
                      faz 1 requisição extra por disco, demora o dobro
    --pasta N         só uma pasta da coleção (0 = todas, padrão)
    --atualizar       ignora o cache e baixa tudo de novo
    --saida ARQ.csv   nome do arquivo de saída

CACHE E RETOMADA
    Cada disco baixado fica salvo em ./discogs_cache/<id>.json. Se o script
    for interrompido (Ctrl+C, queda de internet), rode de novo: ele pula o que
    já baixou. Nas próximas execuções, só discos novos geram requisições.

IMPORTANTE
    O script NUNCA sobrescreve um CSV existente; se o arquivo já existir, cria
    outro com data e hora no nome. Mesmo assim, depois de importar no
    LibreOffice, salve sua cópia de trabalho como .ods e edite essa.
"""

import argparse
import csv
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

API = "https://api.discogs.com"
USER_AGENT = "ColecaoDiscogsExport/1.0 +python"
PAUSA = 1.1  # segundos entre requisições (limite da API: ~60 por minuto)

# Papéis de crédito considerados "compositor"
RE_COMPOSITOR = re.compile(
    r"written|compos|songwriter|lyrics|words by|music by|libretto|lyricist",
    re.IGNORECASE,
)


# --------------------------------------------------------------------------
# Acesso à API
# --------------------------------------------------------------------------
class Discogs:
    def __init__(self, token):
        self.token = token
        self.ultima = 0.0

    def get(self, caminho, params=None):
        url = caminho if caminho.startswith("http") else API + caminho
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        tentativas = 0
        while True:
            espera = PAUSA - (time.time() - self.ultima)
            if espera > 0:
                time.sleep(espera)
            req = urllib.request.Request(url, headers={
                "User-Agent": USER_AGENT,
                "Authorization": f"Discogs token={self.token}",
            })
            self.ultima = time.time()
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    dados = json.loads(r.read().decode("utf-8"))
                    restante = r.headers.get("X-Discogs-Ratelimit-Remaining")
                    if restante is not None and restante.isdigit() and int(restante) < 3:
                        time.sleep(15)
                    return dados
            except urllib.error.HTTPError as e:
                if e.code == 401:
                    sys.exit("Erro 401: token inválido ou ausente.")
                if e.code == 404:
                    return None
                if e.code == 429 or e.code >= 500:
                    tentativas += 1
                    if tentativas > 6:
                        raise
                    pausa = 15 * tentativas
                    print(f"    servidor pediu pausa (HTTP {e.code}); aguardando {pausa}s...")
                    time.sleep(pausa)
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                tentativas += 1
                if tentativas > 6:
                    raise
                pausa = 10 * tentativas
                print(f"    falha de conexão; nova tentativa em {pausa}s...")
                time.sleep(pausa)


def listar_colecao(api, usuario, pasta):
    itens = []
    caminho = f"/users/{urllib.parse.quote(usuario)}/collection/folders/{pasta}/releases"
    params = {"per_page": 100, "page": 1, "sort": "artist", "sort_order": "asc"}
    while True:
        dados = api.get(caminho, params) or {}
        itens.extend(dados.get("releases", []))
        pag = dados.get("pagination", {})
        print(f"  lendo coleção: página {pag.get('page', 1)} de {pag.get('pages', 1)}")
        if pag.get("page", 1) >= pag.get("pages", 1):
            break
        params["page"] += 1
    return itens


def em_cache(api, caminho, arquivo, atualizar):
    if arquivo.exists() and not atualizar:
        return json.loads(arquivo.read_text(encoding="utf-8"))
    dados = api.get(caminho)
    if dados is not None:
        arquivo.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    return dados


# --------------------------------------------------------------------------
# Formatação
# --------------------------------------------------------------------------
def limpa(texto):
    """Remove quebras de linha (atrapalham a edição na planilha)."""
    if texto is None:
        return ""
    return re.sub(r"\s*[\r\n]+\s*", " / ", str(texto)).strip()


def nome_artista(a):
    nome = a.get("anv") or a.get("name", "")
    return re.sub(r"\s\(\d+\)$", "", nome)  # tira o "(2)" de desambiguação


def juntar_artistas(lista):
    lista = lista or []
    saida = ""
    for i, a in enumerate(lista):
        saida += nome_artista(a)
        if i < len(lista) - 1:
            j = (a.get("join") or "").strip()
            if not j or j == ",":
                saida += ", "
            else:
                saida += f" {j} "
    return saida.strip()


def formatar_creditos(creditos):
    """[{role, name}, ...] -> 'Bass: Fulano | Written-By: A, B'"""
    por_papel = {}
    for c in creditos:
        papel = (c.get("role") or "?").strip()
        nome = nome_artista(c)
        por_papel.setdefault(papel, [])
        if nome not in por_papel[papel]:
            por_papel[papel].append(nome)
    return " | ".join(f"{p}: {', '.join(n)}" for p, n in por_papel.items())


def compositores(creditos):
    nomes = []
    for c in creditos:
        if RE_COMPOSITOR.search(c.get("role") or ""):
            n = nome_artista(c)
            if n not in nomes:
                nomes.append(n)
    return ", ".join(nomes)


def segundos(duracao):
    if not duracao:
        return ""
    try:
        nums = [int(p) for p in duracao.strip().split(":")]
    except ValueError:
        return ""
    total = 0
    for n in nums:
        total = total * 60 + n
    return total


def faixas_do_credito(spec, posicoes):
    """Interpreta o campo 'tracks' de um crédito ('A1 to A3, B2').
    Retorna None se o crédito vale para o disco todo."""
    spec = (spec or "").strip()
    if not spec:
        return None
    alvo = set()
    for parte in re.split(r"\s*[,&]\s*", spec):
        parte = parte.strip()
        if not parte:
            continue
        m = re.match(r"(.+?)\s+to\s+(.+)$", parte, re.IGNORECASE)
        if m:
            ini, fim = m.group(1).strip(), m.group(2).strip()
            if ini in posicoes and fim in posicoes:
                i, f = posicoes.index(ini), posicoes.index(fim)
                alvo.update(posicoes[min(i, f):max(i, f) + 1])
            else:
                alvo.update([ini, fim])
        elif parte in posicoes:
            alvo.add(parte)
        elif re.fullmatch(r"[A-Za-z]+", parte):
            # só a letra do lado ("A") -> todas as faixas desse lado
            alvo.update(p for p in posicoes if re.match(rf"{parte}\d", p))
        else:
            alvo.add(parte)
    return alvo


def achatar_faixas(tracklist):
    """Remove cabeçalhos (guardando-os como 'seção') e expande sub-faixas."""
    saida, secao = [], ""
    for t in tracklist or []:
        tipo = t.get("type_", "track")
        if tipo == "heading":
            secao = t.get("title", "")
            continue
        if tipo == "index" and t.get("sub_tracks"):
            for s in t["sub_tracks"]:
                s2 = dict(s)
                s2["_secao"], s2["_obra"] = secao, t.get("title", "")
                s2["_extra_pai"] = t.get("extraartists") or []
                s2["_artistas_pai"] = t.get("artists") or []
                saida.append(s2)
            continue
        t2 = dict(t)
        t2["_secao"], t2["_obra"] = secao, ""
        t2["_extra_pai"], t2["_artistas_pai"] = [], []
        saida.append(t2)
    return saida


# --------------------------------------------------------------------------
# Montagem das linhas
# --------------------------------------------------------------------------
def linhas_do_disco(item, rel, master, nomes_pastas, nomes_campos):
    info = item.get("basic_information", {})
    rel = rel or {}

    campos_usuario = {}
    for n in item.get("notes") or []:
        nome = nomes_campos.get(n.get("field_id"), f"campo {n.get('field_id')}")
        campos_usuario[nome] = limpa(n.get("value"))

    gravadoras = rel.get("labels") or info.get("labels") or []
    formatos = rel.get("formats") or info.get("formats") or []

    def fmt_formato(f):
        partes = [f"{f.get('qty', '1')}x {f.get('name', '')}".strip()]
        partes += f.get("descriptions") or []
        if f.get("text"):
            partes.append(f["text"])
        return ", ".join(partes)

    comunidade = rel.get("community") or {}
    nota_com = (comunidade.get("rating") or {})

    disco = {
        "release_id": item.get("id"),
        "artista_disco": juntar_artistas(rel.get("artists") or info.get("artists")),
        "titulo_disco": rel.get("title") or info.get("title", ""),
        "ano": rel.get("year") or info.get("year") or "",
        "data_lancamento": rel.get("released", ""),
        "ano_original": (master or {}).get("year", "") if master else "",
        "pais": rel.get("country", ""),
        "gravadoras": "; ".join(l.get("name", "") for l in gravadoras),
        "catalogo": "; ".join(l.get("catno", "") for l in gravadoras),
        "formato": " + ".join(fmt_formato(f) for f in formatos),
        "generos": ", ".join(rel.get("genres") or info.get("genres") or []),
        "estilos": ", ".join(rel.get("styles") or info.get("styles") or []),
        "pasta": nomes_pastas.get(item.get("folder_id"), item.get("folder_id", "")),
        "data_adicao": (item.get("date_added") or "")[:10],
        "minha_avaliacao": item.get("rating") or "",
    }

    tracklist = achatar_faixas(rel.get("tracklist"))
    posicoes = [(t.get("position") or "").strip() for t in tracklist]

    # Créditos do disco: gerais x específicos de faixas
    creditos_gerais, creditos_por_faixa, nao_casados = [], {}, []
    for c in rel.get("extraartists") or []:
        alvo = faixas_do_credito(c.get("tracks"), posicoes)
        if alvo is None:
            creditos_gerais.append(c)
            continue
        casou = False
        for p in alvo:
            if p in posicoes:
                creditos_por_faixa.setdefault(p, []).append(c)
                casou = True
        if not casou:
            c2 = dict(c)
            c2["role"] = f"{c.get('role', '')} (faixas {c.get('tracks')})"
            nao_casados.append(c2)

    final = {
        "creditos_disco": formatar_creditos(creditos_gerais + nao_casados),
        "empresas": " | ".join(
            f"{e.get('entity_type_name', '')}: {e.get('name', '')}"
            for e in rel.get("companies") or []),
        "identificadores": " | ".join(
            f"{i.get('type', '')}"
            + (f" ({i['description']})" if i.get("description") else "")
            + f": {i.get('value', '')}"
            for i in rel.get("identifiers") or []),
        "notas_disco": limpa(rel.get("notes")),
        "master_id": rel.get("master_id") or info.get("master_id") or "",
        "qualidade_dados": rel.get("data_quality", ""),
        "comunidade_tem": comunidade.get("have", ""),
        "comunidade_quer": comunidade.get("want", ""),
        "comunidade_nota": nota_com.get("average", ""),
        "url_discogs": rel.get("uri") or f"https://www.discogs.com/release/{item.get('id')}",
        "instance_id": item.get("instance_id", ""),
    }

    linhas = []
    if not tracklist:
        linha = dict(disco)
        linha.update({k: "" for k in COLUNAS_FAIXA})
        linha["compositores"] = compositores(creditos_gerais)
        linha.update(campos_usuario)
        linha.update(final)
        return [linha]

    for n, t in enumerate(tracklist, start=1):
        pos = (t.get("position") or "").strip()
        creditos_faixa = (list(t.get("_extra_pai") or [])
                          + list(t.get("extraartists") or [])
                          + creditos_por_faixa.get(pos, []))
        artistas = t.get("artists") or t.get("_artistas_pai")
        linha = dict(disco)
        linha.update({
            "secao": t.get("_secao", ""),
            "faixa_n": n,
            "posicao": pos,
            "obra": t.get("_obra", ""),
            "titulo_faixa": t.get("title", ""),
            "artista_faixa": juntar_artistas(artistas) if artistas else disco["artista_disco"],
            "duracao": t.get("duration", ""),
            "duracao_seg": segundos(t.get("duration")),
            "compositores": compositores(creditos_faixa + creditos_gerais),
            "creditos_faixa": formatar_creditos(creditos_faixa),
        })
        linha.update(campos_usuario)
        linha.update(final)
        linhas.append(linha)
    return linhas


COLUNAS_DISCO = ["release_id", "artista_disco", "titulo_disco", "ano", "data_lancamento",
                 "ano_original", "pais", "gravadoras", "catalogo", "formato", "generos",
                 "estilos", "pasta", "data_adicao", "minha_avaliacao"]
COLUNAS_FAIXA = ["secao", "faixa_n", "posicao", "obra", "titulo_faixa", "artista_faixa",
                 "duracao", "duracao_seg", "compositores", "creditos_faixa"]
COLUNAS_FINAIS = ["creditos_disco", "empresas", "identificadores", "notas_disco",
                  "master_id", "qualidade_dados", "comunidade_tem", "comunidade_quer",
                  "comunidade_nota", "url_discogs", "instance_id"]


# --------------------------------------------------------------------------
# Principal
# --------------------------------------------------------------------------
def main():
    p = argparse.ArgumentParser(description="Exporta a coleção do Discogs para CSV (uma linha por faixa).")
    p.add_argument("--token", default=os.environ.get("DISCOGS_TOKEN"))
    p.add_argument("--pasta", type=int, default=0)
    p.add_argument("--saida", default="discogs_colecao.csv")
    p.add_argument("--cache", default="discogs_cache")
    p.add_argument("--atualizar", action="store_true")
    p.add_argument("--ano-original", action="store_true")
    p.add_argument("--limite", type=int, default=0)
    a = p.parse_args()

    if not a.token:
        sys.exit("Informe o token: --token SEU_TOKEN (ou variável DISCOGS_TOKEN).\n"
                 "Gere em https://www.discogs.com/settings/developers")

    api = Discogs(a.token)
    cache = Path(a.cache)
    cache.mkdir(exist_ok=True)

    ident = api.get("/oauth/identity")
    usuario = ident["username"]
    print(f"Usuário: {usuario}")

    pastas = api.get(f"/users/{urllib.parse.quote(usuario)}/collection/folders") or {}
    nomes_pastas = {f["id"]: f["name"] for f in pastas.get("folders", [])}
    campos = api.get(f"/users/{urllib.parse.quote(usuario)}/collection/fields") or {}
    nomes_campos = {f["id"]: f["name"] for f in campos.get("fields", [])}

    itens = listar_colecao(api, usuario, a.pasta)
    if a.limite:
        itens = itens[:a.limite]
    total = len(itens)
    print(f"{total} itens na coleção. Baixando detalhes de cada disco...")

    todas, inicio = [], time.time()
    for i, item in enumerate(itens, start=1):
        rid = item.get("id")
        rel = em_cache(api, f"/releases/{rid}", cache / f"{rid}.json", a.atualizar)
        master = None
        if a.ano_original and rel and rel.get("master_id"):
            mid = rel["master_id"]
            master = em_cache(api, f"/masters/{mid}", cache / f"master_{mid}.json", a.atualizar)
        todas.extend(linhas_do_disco(item, rel, master, nomes_pastas, nomes_campos))

        if i % 10 == 0 or i == total:
            dec = time.time() - inicio
            resta = dec / i * (total - i)
            titulo = (rel or {}).get("title", "")[:40]
            print(f"  {i}/{total}  ({titulo})  ~{int(resta // 60)} min restantes")

    colunas_usuario = [nomes_campos[k] for k in sorted(nomes_campos)]
    colunas = COLUNAS_DISCO + COLUNAS_FAIXA + colunas_usuario + COLUNAS_FINAIS
    if not a.ano_original:
        colunas.remove("ano_original")

    saida = Path(a.saida)
    if saida.exists():
        saida = saida.with_name(f"{saida.stem}_{datetime.now():%Y%m%d_%H%M%S}{saida.suffix}")

    with open(saida, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=colunas, delimiter=";", extrasaction="ignore",
                           quoting=csv.QUOTE_MINIMAL)
        w.writeheader()
        w.writerows(todas)

    print(f"\nPronto: {len(todas)} linhas (faixas) de {total} discos gravadas em {saida}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrompido. Rode de novo para continuar: o que já foi baixado está no cache.")
