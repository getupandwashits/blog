import type { APIRoute } from 'astro';
import { toAbsoluteUrl } from '../utils/paths';

export const GET: APIRoute = ({ site }) => {
  const sitemapUrl = toAbsoluteUrl('/sitemap-index.xml', site);
  const body = `User-agent: *\nAllow: /\n\nSitemap: ${sitemapUrl}\n`;
  return new Response(body, {
    headers: { 'Content-Type': 'text/plain; charset=utf-8' },
  });
};
