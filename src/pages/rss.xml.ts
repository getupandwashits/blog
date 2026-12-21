import rss from '@astrojs/rss';
import type { APIContext } from 'astro';
import { SITE } from '../consts';
import { toAbsoluteUrl } from '../utils/paths';
import { getPublishedPosts } from '../utils/posts';

export async function GET(context: APIContext) {
  const posts = await getPublishedPosts();
  const siteRoot = toAbsoluteUrl('/', context.site);

  return rss({
    title: SITE.title,
    description: SITE.description,
    site: siteRoot,
    items: posts.map((post) => ({
      title: post.data.title,
      pubDate: post.data.pubDate,
      description: post.data.description,
      categories: post.data.tags,
      link: `posts/${post.id}/`,
    })),
  });
}
