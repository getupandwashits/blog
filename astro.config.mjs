import { defineConfig } from 'astro/config';
import sitemap from '@astrojs/sitemap';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';

// Priority: explicit SITE_URL (custom domain / production override)
// -> Cloudflare Pages auto-injected CF_PAGES_URL
// -> GitHub Pages default.
const site =
  process.env.SITE_URL ||
  process.env.CF_PAGES_URL ||
  'https://getupandwashits.github.io';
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
