"""Cliente HTTP simples para a API do Discogs, com throttling e paginação."""

import time
from typing import Optional

import requests

API_BASE = "https://api.discogs.com"
USER_AGENT = "MinhaColecaoV1/1.0"


class DiscogsClient:
    """Wrapper fino sobre a API REST do Discogs.

    Respeita o rate limit (60 req/min autenticado) espaçando as chamadas,
    tratando respostas 429 com o header ``Retry-After`` e refazendo a
    requisição em caso de erro de rede transitório (conexão resetada,
    timeout etc.).
    """

    def __init__(
        self,
        token: str,
        user_agent: str = USER_AGENT,
        min_interval: float = 1.05,
        max_retries: int = 5,
    ):
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Discogs token={token}",
                "User-Agent": user_agent,
            }
        )
        self.min_interval = min_interval
        self.max_retries = max_retries
        self._last_request_ts = 0.0

    def _throttle(self):
        elapsed = time.monotonic() - self._last_request_ts
        if elapsed < self.min_interval:
            time.sleep(self.min_interval - elapsed)

    def get(self, path_or_url: str, params: Optional[dict] = None) -> dict:
        url = path_or_url if path_or_url.startswith("http") else f"{API_BASE}{path_or_url}"
        attempt = 0
        while True:
            self._throttle()
            try:
                resp = self.session.get(url, params=params, timeout=30)
            except (requests.ConnectionError, requests.Timeout) as exc:
                attempt += 1
                if attempt > self.max_retries:
                    raise
                wait = min(2**attempt, 30)
                print(f"  Erro de rede ({exc.__class__.__name__}), tentativa {attempt}/{self.max_retries}, aguardando {wait}s...")
                time.sleep(wait)
                continue
            finally:
                self._last_request_ts = time.monotonic()

            if resp.status_code == 429:
                retry_after = int(resp.headers.get("Retry-After", "5"))
                print(f"  Rate limit atingido, aguardando {retry_after}s...")
                time.sleep(retry_after)
                continue

            if resp.status_code >= 500:
                attempt += 1
                if attempt > self.max_retries:
                    resp.raise_for_status()
                wait = min(2**attempt, 30)
                print(f"  Erro {resp.status_code} do servidor, tentativa {attempt}/{self.max_retries}, aguardando {wait}s...")
                time.sleep(wait)
                continue

            resp.raise_for_status()
            return resp.json()

    def paginate(self, path: str, params: Optional[dict] = None, items_key: str = "releases"):
        """Itera por todas as páginas de um endpoint paginado do Discogs."""
        params = dict(params or {})
        params.setdefault("per_page", 100)
        page = 1
        while True:
            params["page"] = page
            data = self.get(path, params=params)
            items = data.get(items_key, [])
            yield from items

            pagination = data.get("pagination", {})
            if page >= pagination.get("pages", 1):
                break
            page += 1

    def get_collection_releases(self, username: str, folder_id: int = 0):
        """Itens da coleção (folder 0 = "All"). Cada item traz basic_information + metadados da cópia."""
        return self.paginate(
            f"/users/{username}/collection/folders/{folder_id}/releases",
            items_key="releases",
        )

    def get_release(self, release_id: int) -> dict:
        """Detalhe completo de um release: tracklist, créditos, labels, imagens etc."""
        return self.get(f"/releases/{release_id}")

    def get_master(self, master_id: int) -> dict:
        """Master = o "álbum" que agrupa todas as prensagens; `year` é o ano do lançamento original."""
        return self.get(f"/masters/{master_id}")

    def get_collection_folders(self, username: str) -> list[dict]:
        """Pastas da coleção ([{id, name, count}]); a 0 é "All"."""
        return self.get(f"/users/{username}/collection/folders").get("folders", [])

    def get_collection_fields(self, username: str) -> list[dict]:
        """Campos de coleção por cópia ([{id, name, ...}]), ex.: "Media Condition", "Notes"."""
        return self.get(f"/users/{username}/collection/fields").get("fields", [])
