import "./BottomNav.css";

export type Tab = "albums" | "artists" | "search" | "stats" | "collection";

const TABS: { id: Tab; label: string; icon: string }[] = [
  { id: "albums", label: "Álbuns", icon: "💿" },
  { id: "artists", label: "Artistas", icon: "🎤" },
  { id: "search", label: "Buscar", icon: "🔎" },
  { id: "collection", label: "Coleção", icon: "🗃️" },
  { id: "stats", label: "Estatísticas", icon: "📊" },
];

export function BottomNav({ active, onChange }: { active: Tab; onChange: (t: Tab) => void }) {
  return (
    <nav className="bottomnav">
      {TABS.map((t) => (
        <button
          key={t.id}
          className={`bottomnav-item${active === t.id ? " is-active" : ""}`}
          onClick={() => onChange(t.id)}
        >
          <span className="bottomnav-icon">{t.icon}</span>
          <span className="bottomnav-label">{t.label}</span>
        </button>
      ))}
    </nav>
  );
}
