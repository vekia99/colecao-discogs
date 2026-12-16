import { useFetch } from "../hooks/useFetch";
import { useRefresh } from "../hooks/useRefresh";
import { useTheme } from "../hooks/useTheme";
import { api } from "../api/client";
import "./TopBar.css";

function fmt(h: number, m: number): string {
  return `${h}h${String(m).padStart(2, "0")}`;
}

/** Barra fixa no topo: sempre visível, mostra horas tocadas pela agulha (só
 * vinil), horas do laser (só CD), total de faixas ouvidas e horas totais
 * ouvidas (todas as mídias) — os quatro na mesma linha. O detalhamento por mídia (vinil/CD) fica na aba
 * Estatísticas, pra não poluir a topbar. Também tem o botão de alternar
 * dark/light mode (ver hooks/useTheme.ts) e, do lado oposto, o ✏️ que abre a
 * tela de cadastro/edição de dados (screens/EditorModal.tsx) — fica aqui e
 * não na barra inferior, que já está cheia no celular. */
export function TopBar({ onOpenEditor }: { onOpenEditor: () => void }) {
  const { refreshKey } = useRefresh();
  const { data } = useFetch(() => api.topbar(), [refreshKey]);
  const { theme, toggleTheme } = useTheme();

  return (
    <header className="topbar">
      <div className="topbar-title-row">
        <button className="topbar-icon-btn" onClick={onOpenEditor} aria-label="Editar dados" title="Editar dados">
          ✏️
        </button>
        <div className="topbar-title">Minha Coleção</div>
        <button
          className="topbar-icon-btn topbar-theme-toggle"
          onClick={toggleTheme}
          aria-label={theme === "dark" ? "Mudar para modo claro" : "Mudar para modo escuro"}
          title={theme === "dark" ? "Modo claro" : "Modo escuro"}
        >
          {theme === "dark" ? "☀️" : "🌙"}
        </button>
      </div>
      <div className="topbar-stats">
        <div className="topbar-stat" title="Horas tocadas pela agulha (vinil)">
          <span className="topbar-stat-icon">🪡</span>
          <span className="topbar-stat-value">{data ? fmt(data.needle.hours, data.needle.minutes) : "—"}</span>
        </div>
        <div className="topbar-stat" title="Horas tocadas pelo laser (CD)">
          <span className="topbar-stat-icon">💿</span>
          <span className="topbar-stat-value">{data ? fmt(data.laser.hours, data.laser.minutes) : "—"}</span>
        </div>
        <div className="topbar-stat" title="Total de faixas ouvidas (todas as mídias)">
          <span className="topbar-stat-icon">♪</span>
          <span className="topbar-stat-value">{data ? data.total_tracks_played : "—"}</span>
        </div>
        <div className="topbar-stat" title="Horas totais ouvidas (todas as mídias)">
          <span className="topbar-stat-icon">⏱</span>
          <span className="topbar-stat-value">{data ? fmt(data.total.hours, data.total.minutes) : "—"}</span>
        </div>
      </div>
    </header>
  );
}
