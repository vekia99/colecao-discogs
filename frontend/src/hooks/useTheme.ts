import { useEffect, useState } from "react";

export type Theme = "dark" | "light";

const STORAGE_KEY = "theme";

function readStoredTheme(): Theme {
  const stored = localStorage.getItem(STORAGE_KEY);
  return stored === "light" ? "light" : "dark"; // "vinil" (escuro) é o padrão do app
}

/** Tema dark/light do app inteiro, alternado por um botão na topbar e
 * lembrado entre sessões (localStorage). A troca real de cor acontece via
 * CSS: aplica `data-theme="light"` na <html> (ausente = tema escuro
 * padrão, ver tokens.css), então cada componente já reage sozinho por já
 * referenciar var(--color-...) em vez de cor crua. */
export function useTheme() {
  const [theme, setTheme] = useState<Theme>(readStoredTheme);

  useEffect(() => {
    if (theme === "light") {
      document.documentElement.setAttribute("data-theme", "light");
    } else {
      document.documentElement.removeAttribute("data-theme");
    }
    localStorage.setItem(STORAGE_KEY, theme);

    // acompanha a cor da barra de status do celular (PWA instalado) com o
    // --color-bg-elevated de cada tema, em vez de deixar fixo no escuro.
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "light" ? "#ffffff" : "#1c1a20");
  }, [theme]);

  function toggleTheme() {
    setTheme((t) => (t === "dark" ? "light" : "dark"));
  }

  return { theme, toggleTheme };
}
