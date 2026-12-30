import { defineConfig, passthroughImageService } from 'astro/config';

import preact from '@astrojs/preact';

// GitHub Pages project site: https://k1kuma.github.io/raccoon-museum/
export default defineConfig({
  site: process.env.SITE_URL || 'https://k1kuma.github.io',
  base: process.env.BASE_PATH || '/raccoon-museum',
  trailingSlash: 'always',
  // Static museum assets do not require native image optimization.
  // Keep the image-processing path disabled while dependency upgrades are reviewed.
  output: 'static',
  image: { service: passthroughImageService() },
  build: { format: 'directory' },
  integrations: [preact({ compat: true })],
  // Bundle visx during SSR so its 'react' imports resolve to preact/compat.
  vite: {
    ssr: { noExternal: [/^@visx\//] },
    environments: { prerender: { resolve: { noExternal: [/^@visx\//] } } },
  },
});