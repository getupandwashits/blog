import { defineConfig } from 'astro/config';
import sitemap from '@astrojs/sitemap';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';

// Defaults work for both GitHub Pages (https://getupandwashits.github.io)
// and Cloudflare Pages (override via SITE_URL env var if using a custom domain).
const site = process.env.SITE_URL || 'https://getupandwashits.github.io';
const base = process.env.SITE_BASE || '/';

export default defineConfig({
  site,
  base,
  integrations: [sitemap()],
  markdown: {
    remarkPlugins: [remarkMath],
    rehypePlugins: [rehypeKatex],
    shikiConfig: {
      themes: {
        light: 'github-light',
        dark: 'github-dark',
      },
      wrap: true,
    },
  },
});
