import { useState, type MouseEvent } from "react";
import "./TrackRow.css";

interface TrackRowProps {
  position?: string;
  title: string;
  duration?: string | null;
  /** true quando `duration` não veio cadastrada no Discogs e foi estimada
   * (média das faixas do álbum que têm duração) — mostra em vermelho. */
  durationEstimated?: boolean;
  subtitle?: string;
  playCount: number;
  playable: boolean;
  onRegisterPlay: () => Promise<void>;
  /** opcional: torna a linha inteira clicável (ex.: abrir o álbum a partir
   * de um resultado de busca, ou a ficha técnica da própria faixa), sem
   * interferir no botão de tocar. */
  onClickRow?: () => void;
  /** true quando essa faixa tem ficha técnica própria (créditos específicos
   * dela, além dos créditos gerais do álbum) — mostra um indicador "ⓘ" pra
   * dar a entender que dá pra tocar na linha e ver mais. */
  hasCredits?: boolean;
}

/** Uma faixa numa lista (dentro do álbum ou num resultado de busca), com o
 * botão "✔ Ouvi", que registra "essa faixa tocou inteira" (1 play_event). Só é clicável quando
 * `playable` (faixa de verdade, não heading/index do tracklist). */
export function TrackRow({
  position,
  title,
  duration,
  durationEstimated,
  subtitle,
  playCount,
  playable,
  onRegisterPlay,
  onClickRow,
  hasCredits,
}: TrackRowProps) {
  const [pending, setPending] = useState(false);

  async function handlePlayClick(e: MouseEvent) {
    e.stopPropagation();
    if (pending || !playable) return;
    setPending(true);
    try {
      await onRegisterPlay();
    } finally {
      setPending(false);
    }
  }

  return (
    <li className="track-row" onClick={onClickRow} style={onClickRow ? { cursor: "pointer" } : undefined}>
      <div className="track-row-info">
        {position && <span className="track-row-position">{position}</span>}
        <div className="track-row-text">
          <div className="track-row-title">{title}</div>
          {subtitle && <div className="track-row-subtitle">{subtitle}</div>}
        </div>
      </div>
      <div className="track-row-meta">
        {hasCredits && (
          <span className="track-row-credits-icon" title="Tem ficha técnica própria — toque pra ver">
            ⓘ
          </span>
        )}
        {duration && (
          <span
            className={durationEstimated ? "track-row-duration track-row-duration-estimated" : "track-row-duration"}
            title={durationEstimated ? "Duração não cadastrada — valor estimado pela média das faixas do álbum" : undefined}
          >
            {duration}
          </span>
        )}
        {playCount > 0 && (
          <span className="track-row-count" title="Vezes que a faixa foi ouvida">
            {playCount}×
          </span>
        )}
        {playable && (
          <button
            className="track-row-play"
            onClick={handlePlayClick}
            disabled={pending}
            aria-label="Marcar faixa como ouvida inteira"
            title="Marcar faixa como ouvida inteira"
          >
            {pending ? "…" : "✔ Ouvi"}
          </button>
        )}
      </div>
    </li>
  );
}
