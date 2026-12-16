import "./MediaBadge.css";

/** Selo pequeno indicando a mídia (Vinil/CD) — cor vem dos tokens globais
 * (--color-vinyl / --color-cd), nunca hardcoded no componente. */
export function MediaBadge({ media, className }: { media: string | null | undefined; className?: string }) {
  if (!media) return null;
  const isVinyl = media === "Vinyl";
  return (
    <span
      className={`media-badge ${isVinyl ? "media-badge-vinyl" : "media-badge-cd"} ${className ?? ""}`}
    >
      {isVinyl ? "Vinil" : media}
    </span>
  );
}
