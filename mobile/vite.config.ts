import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { VitePWA } from 'vite-plugin-pwa'

// https://vite.dev/config/
export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      registerType: 'autoUpdate',
      includeAssets: ['favicon.svg', 'logo.svg', 'icons/apple-touch-icon.png'],
      manifest: {
        id: 'com.rombines.dental',
        name: 'Rombines Dental Clinic',
        short_name: 'Rombines',
        description: 'Confident care for every smile — Dental Clinic Management & Patient Portal',
        theme_color: '#102c3e',
        background_color: '#f7f2e9',
        display: 'standalone',
        orientation: 'portrait-primary',
        start_url: '/',
        scope: '/',
        categories: ['medical', 'health', 'productivity'],
        icons: [
          {
            src: '/icons/icon-192x192.png',
            sizes: '192x192',
            type: 'image/png',
            purpose: 'any',
          },
          {
            src: '/icons/icon-512x512.png',
            sizes: '512x512',
            type: 'image/png',
            purpose: 'any',
          },
          {
            src: '/icons/maskable-512x512.png',
            sizes: '512x512',
            type: 'image/png',
            purpose: 'maskable',
          },
        ],
      },
      workbox: {
        // Cache only static assets (scripts, styles, html, images, fonts)
        globPatterns: ['**/*.{js,css,html,svg,png,woff2,ttf}'],
        // Security requirement: NEVER cache API responses containing medical records, tokens, or private patient data.
        navigateFallbackDenylist: [/^\/api\//, /^\/appointments\//, /^\/patients\//, /^\/dental-records\//, /^\/django-admin\//],
        runtimeCaching: [
          {
            urlPattern: /^https:\/\/fonts\.(?:googleapis|gstatic)\.com\/.*/i,
            handler: 'CacheFirst',
            options: {
              cacheName: 'google-fonts-cache',
              expiration: {
                maxEntries: 10,
                maxAgeSeconds: 60 * 60 * 24 * 365, // 1 year
              },
              cacheableResponse: {
                statuses: [0, 200],
              },
            },
          },
          {
            // All API routes MUST use NetworkOnly to guarantee confidential health data is never cached on disk unsafely
            urlPattern: /^\/api\/.*|^\/appointments\/.*|^\/dental-records\/.*|^\/patients\/.*/i,
            handler: 'NetworkOnly',
          },
        ],
      },
    }),
  ],
})
