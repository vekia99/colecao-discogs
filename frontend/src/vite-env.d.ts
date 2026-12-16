/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** URL base da API em dev (ex.: http://localhost:8000). Vazio em produção
   * — o frontend é servido pelo mesmo serviço FastAPI (ver backend/app/main.py). */
  readonly VITE_API_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
