import type { ReactNode } from "react";
import "./Modal.css";

/** "Janela" de tela cheia dentro do app-shell — é assim que o app mostra
 * detalhe (de álbum, de artista) sem nunca navegar pra fora do shell fixo
 * nem introduzir rolagem de página (ver CLAUDE.md: "todas as informações
 * devem ser mostradas em janelas"). O próprio corpo da janela é a única
 * área que rola, de forma contida. `footer` (opcional) fica fixo embaixo,
 * fora da rolagem — usado pelos botões Salvar/Cancelar de formulário. */
export function Modal({
  title,
  onClose,
  children,
  footer,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <div className="modal-overlay" role="dialog" aria-modal="true" aria-label={title}>
      <div className="modal-window">
        <header className="modal-header">
          <h2 className="modal-title">{title}</h2>
          <button className="modal-close" onClick={onClose} aria-label="Fechar">
            ✕
          </button>
        </header>
        <div className="modal-body">{children}</div>
        {footer && <footer className="modal-footer">{footer}</footer>}
      </div>
    </div>
  );
}
