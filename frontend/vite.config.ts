import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { VitePWA } from 'vite-plugin-pwa'

// https://vite.dev/config/
export default defineConfig({
  server: {
    // host: true expõe o dev server em todas as interfaces de rede (não só
    // localhost), pra dar pra abrir a URL do celular na mesma rede Wi-Fi —
    // sem isso, "127.0.0.1"/"localhost" só resolve pro próprio celular, não
    // pro computador (era exatamente esse o motivo de não abrir no celular).
    // O terminal do `npm run dev` imprime a URL "Network:" pra usar.
    host: true,
    proxy: {
      // Chamadas de API do front sempre são relativas (/api/..., ver
      // src/api/client.ts) e passam por aqui até o backend local. Isso
      // evita depender de VITE_API_URL/CORS: o navegador (inclusive o do
      // celular) só fala com a origem do Vite, nunca direto com o backend
      // — igual à produção, onde os dois já são a mesma origem.
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
  plugins: [
    react(),
    // Torna o app instalável ("Adicionar à tela inicial" / "Instalar app")
    // no Android e no iOS: gera manifest.webmanifest + service worker a
    // partir do build. Só os arquivos estáticos do build (JS/CSS/HTML/
    // ícones) são pré-cacheados — /api/* nunca é interceptado pelo service
    // worker, então estatísticas de audição e coleção sempre vêm da rede,
    // nunca de cache desatualizado.
    VitePWA({
      registerType: 'autoUpdate',
      includeAssets: ['favicon.svg', 'apple-touch-icon.png'],
      manifest: {
        // PWA_NAME/PWA_SHORT_NAME (opcionais, no momento do build) trocam o
        // nome do app instalado no celular.
        name: process.env.PWA_NAME || 'Minha Coleção — Vinil & CD',
        short_name: process.env.PWA_SHORT_NAME || 'Minha Coleção',
        description:
          'Coleção de vinil/CD, faixas ouvidas e horas tocadas pela agulha.',
        start_url: '/',
        display: 'standalone',
        orientation: 'portrait',
        background_color: '#121014',
        theme_color: '#121014',
        icons: [
          { src: '/icon-192.png', sizes: '192x192', type: 'image/png', purpose: 'any' },
          { src: '/icon-512.png', sizes: '512x512', type: 'image/png', purpose: 'any' },
          {
            src: '/icon-maskable-512.png',
            sizes: '512x512',
            type: 'image/png',
            purpose: 'maskable',
          },
        ],
      },
      workbox: {
        // Nenhuma rota de API entra no precache/runtime cache do workbox
        // por padrão — só listamos aqui pra deixar explícito que é
        // intencional, não esquecimento.
        navigateFallbackDenylist: [/^\/api\//],
      },
    }),
  ],
})
