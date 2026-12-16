import { api } from "../api/client";
import type { RegisterWearPartInput, WearPartInfo } from "../api/types";

/** O que muda entre a agulha (vinil) e o laser (CD): textos e rotas da API.
 * A regra de cálculo é a mesma (backend/app/utils/wear_parts.py). */
export interface WearPartConfig {
  title: string; // "Agulha"
  icon: string; // "🪡"
  /** "da agulha" / "do laser", para os rótulos */
  of: string;
  /** texto quando não há cadastro: "Nenhuma agulha cadastrada ainda." */
  emptyText: string;
  modelPlaceholder: string;
  /** "Já tocado com essa agulha antes de cadastrar (h:m:s)" */
  priorLabel: string;
  /** "troque a agulha" */
  replaceText: string;
  /** "de vinil": que execuções desgastam a peça */
  media: string;
  load: () => Promise<WearPartInfo | null>;
  save: (body: RegisterWearPartInput) => Promise<WearPartInfo>;
}

export const NEEDLE_CONFIG: WearPartConfig = {
  title: "Agulha",
  icon: "🪡",
  of: "da agulha",
  emptyText: "Nenhuma agulha cadastrada ainda.",
  modelPlaceholder: "ex.: Audio-Technica AT-VM95E",
  priorLabel: "Já tocado com essa agulha antes de cadastrar (h:m:s)",
  replaceText: "troque a agulha",
  media: "de vinil",
  load: api.needle,
  save: api.registerNeedle,
};

export const LASER_CONFIG: WearPartConfig = {
  title: "Laser do CD player",
  icon: "💿",
  of: "do laser",
  emptyText: "Nenhum laser cadastrado ainda.",
  modelPlaceholder: "ex.: Sony CDP-XE370",
  priorLabel: "Já tocado com esse laser antes de cadastrar (h:m:s)",
  replaceText: "troque o laser",
  media: "de CD",
  load: api.laser,
  save: api.registerLaser,
};
