import { useEffect, useState } from "react";
import { useRefresh } from "../hooks/useRefresh";
import type { WearPartInfo } from "../api/types";
import type { WearPartConfig } from "./wearParts";
import "./WearPartCard.css";

function todayISO(): string {
  return new Date().toISOString().slice(0, 10);
}

function fmtDateBR(iso: string): string {
  const [y, m, d] = iso.split("-");
  return `${d}/${m}/${y}`;
}

// "Vida útil" e "vida útil restante" são exibidas em horas:minutos:segundos
// (ex.: "3045:00:00") — a hora não é limitada a 2 dígitos (pode passar de
// milhares de horas), só minuto e segundo ganham zero à esquerda.
function fmtHMS(totalSeconds: number): string {
  const clamped = Math.max(Math.round(totalSeconds), 0);
  const h = Math.floor(clamped / 3600);
  const m = Math.floor((clamped % 3600) / 60);
  const s = clamped % 60;
  return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

// Campo "vida útil" mostra separador de milhar (pt-BR: "60.000"), sem casa
// decimal — mas o estado guarda só os dígitos crus, sem formatação.
function formatThousands(rawDigits: string): string {
  return rawDigits ? Number(rawDigits).toLocaleString("pt-BR") : "";
}

function parseThousands(display: string): string {
  return display.replace(/\D/g, "");
}

function secondsToHMSParts(totalSeconds: number): { h: string; m: string; s: string } {
  const clamped = Math.max(Math.round(totalSeconds), 0);
  const h = Math.floor(clamped / 3600);
  const m = Math.floor((clamped % 3600) / 60);
  const s = clamped % 60;
  return { h: h ? String(h) : "", m: m ? String(m) : "", s: s ? String(s) : "" };
}

/** Card de controle de uma peça que se gasta com o uso (agulha ou laser):
 * modelo, vida útil cadastrada (minutos), vida útil restante (vida útil menos
 * o tempo tocado na mídia desde a data da troca, mais o uso anterior ao
 * cadastro) e a data da troca — com formulário pra cadastrar/registrar uma
 * troca nova. */
export function WearPartCard({ config }: { config: WearPartConfig }) {
  const { refreshKey, bump } = useRefresh();
  const [part, setPart] = useState<WearPartInfo | null | undefined>(undefined);
  const [editing, setEditing] = useState(false);
  const [model, setModel] = useState("");
  const [usefulLife, setUsefulLife] = useState("");
  const [replacedAt, setReplacedAt] = useState(todayISO());
  const [priorH, setPriorH] = useState("");
  const [priorM, setPriorM] = useState("");
  const [priorS, setPriorS] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    try {
      const n = await config.load();
      setPart(n);
    } catch {
      setPart(null);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshKey]);

  function openForm() {
    setModel(part?.model ?? "");
    setUsefulLife(part ? String(part.useful_life_minutes) : "");
    setReplacedAt(todayISO());
    const prior = secondsToHMSParts(part?.prior_usage_seconds ?? 0);
    setPriorH(prior.h);
    setPriorM(prior.m);
    setPriorS(prior.s);
    setError(null);
    setEditing(true);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const minutes = Number(usefulLife);
    if (!minutes || minutes <= 0) {
      setError("Informe a vida útil em minutos (maior que zero).");
      return;
    }
    const priorUsageSeconds = (Number(priorH) || 0) * 3600 + (Number(priorM) || 0) * 60 + (Number(priorS) || 0);
    setSaving(true);
    setError(null);
    try {
      const n = await config.save({
        model: model.trim() || null,
        useful_life_minutes: minutes,
        replaced_at: replacedAt,
        prior_usage_seconds: priorUsageSeconds,
      });
      setPart(n);
      setEditing(false);
      bump();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  }

  if (part === undefined) return null;

  // Prévia do "restante" enquanto o formulário é preenchido: se a data da
  // troca não mudou, desconta o que já foi tocado desde ela via play_events
  // (isolado do prior_usage_seconds já salvo, pra não contar ele 2x); se a
  // data mudou (troca nova, o caso mais comum — o formulário já abre com a
  // data de hoje), assume 0 tocado ainda. Sempre soma o "já tocado antes de
  // cadastrar" que está sendo digitado agora.
  const usefulLifeNum = Number(usefulLife) || 0;
  const priorUsageSecondsPreview = (Number(priorH) || 0) * 3600 + (Number(priorM) || 0) * 60 + (Number(priorS) || 0);
  const trackedSecondsPreview =
    part && replacedAt === part.replaced_at ? part.used.total_seconds - part.prior_usage_seconds : 0;
  const usedSecondsPreview = trackedSecondsPreview + priorUsageSecondsPreview;
  const remainingSecondsPreview = usefulLifeNum * 60 - usedSecondsPreview;

  return (
    <div className="wear-card">
      <div className="stats-header">
        <h3 className="section-title">{config.title}</h3>
        {!editing && (
          <button className="stats-history-btn" onClick={openForm}>
            {part ? `${config.icon} Registrar troca` : `${config.icon} Cadastrar`}
          </button>
        )}
      </div>

      {!editing && !part && <p className="empty-state">{config.emptyText}</p>}

      {!editing && part && (
        <div className="stats-summary">
          <div className="stats-summary-card">
            <div className="stats-summary-value">{part.model || "—"}</div>
            <div className="stats-summary-label">{config.icon} modelo {config.of}</div>
          </div>
          <div className="stats-summary-card">
            <div className="stats-summary-value">{fmtHMS(part.useful_life_minutes * 60)}</div>
            <div className="stats-summary-label">⏱ vida útil {config.of}</div>
          </div>
          <div className={`stats-summary-card${part.expired ? " wear-card-expired" : ""}`}>
            <div className="stats-summary-value">{part.expired ? "esgotada" : fmtHMS(part.remaining.total_seconds)}</div>
            <div className="stats-summary-label">
              {part.expired ? `🔴 ${config.replaceText}` : "🟢 vida útil restante"}
              {part.used_estimated && !part.expired && (
                <span
                  className="wear-estimated-tag"
                  title="Alguma faixa contada aqui não tem duração cadastrada no Discogs — o cálculo usou uma duração média estimada em vez do dado real."
                >
                  {" "}
                  ≈ estimado
                </span>
              )}
            </div>
          </div>
          <div className="stats-summary-card">
            <div className="stats-summary-value">{fmtDateBR(part.replaced_at)}</div>
            <div className="stats-summary-label">📅 data da troca</div>
          </div>
        </div>
      )}

      {editing && (
        <form className="wear-form" onSubmit={handleSubmit}>
          <label className="wear-form-field">
            <span>Modelo {config.of}</span>
            <input
              type="text"
              value={model}
              onChange={(e) => setModel(e.target.value)}
              placeholder={config.modelPlaceholder}
            />
          </label>
          <div className="wear-form-row">
            <label className="wear-form-field">
              <span>Vida útil {config.of} (minutos)</span>
              <input
                type="text"
                inputMode="numeric"
                value={formatThousands(usefulLife)}
                onChange={(e) => setUsefulLife(parseThousands(e.target.value))}
                placeholder="ex.: 60.000"
                required
              />
            </label>

            <div className="wear-form-field">
              <span>Restante estimado</span>
              <div
                className={`wear-form-readonly${
                  usefulLifeNum > 0 && remainingSecondsPreview <= 0 ? " wear-form-readonly-expired" : ""
                }`}
              >
                {usefulLifeNum > 0 ? fmtHMS(remainingSecondsPreview) : "—"}
              </div>
            </div>
          </div>

          <div className="wear-form-field">
            <span>{config.priorLabel}</span>
            <div className="wear-form-hms">
              <input
                type="number"
                inputMode="numeric"
                min={0}
                value={priorH}
                onChange={(e) => setPriorH(e.target.value)}
                placeholder="h"
                aria-label="Horas já tocadas antes de cadastrar"
              />
              <span className="wear-form-hms-sep">:</span>
              <input
                type="number"
                inputMode="numeric"
                min={0}
                max={59}
                value={priorM}
                onChange={(e) => setPriorM(e.target.value)}
                placeholder="min"
                aria-label="Minutos já tocados antes de cadastrar"
              />
              <span className="wear-form-hms-sep">:</span>
              <input
                type="number"
                inputMode="numeric"
                min={0}
                max={59}
                value={priorS}
                onChange={(e) => setPriorS(e.target.value)}
                placeholder="seg"
                aria-label="Segundos já tocados antes de cadastrar"
              />
            </div>
          </div>

          <div className="wear-form-row">
            <label className="wear-form-field">
              <span>Data da troca</span>
              <input type="date" value={replacedAt} onChange={(e) => setReplacedAt(e.target.value)} required />
            </label>

            <div className="wear-form-actions">
              <button
                type="button"
                className="wear-form-btn wear-form-btn-secondary"
                onClick={() => setEditing(false)}
                disabled={saving}
              >
                Cancelar
              </button>
              <button type="submit" className="wear-form-btn" disabled={saving}>
                {saving ? "Salvando..." : "Salvar"}
              </button>
            </div>
          </div>

          <p className="wear-form-hint">
            Entram no uso as faixas {config.media} registradas a partir da data da troca, mais o tempo informado acima.
          </p>

          {error && <p className="wear-form-error">{error}</p>}
        </form>
      )}
    </div>
  );
}
