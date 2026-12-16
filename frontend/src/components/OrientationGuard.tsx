import "./OrientationGuard.css";

/** Cobre o app inteiro quando o celular está em paisagem — o app "não pode
 * de forma alguma" ser usado fora do retrato (ver CLAUDE.md). A troca de
 * visibilidade é 100% via media query em global.css; este componente só
 * fornece o conteúdo. */
export function OrientationGuard() {
  return (
    <div className="orientation-guard">
      <span className="orientation-guard-icon">📱</span>
      <p className="orientation-guard-text">Gire o aparelho para o modo retrato para usar o app.</p>
    </div>
  );
}
