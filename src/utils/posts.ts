import { getCollection, type CollectionEntry } from 'astro:content';

export type PostEntry = CollectionEntry<'posts'>;

/** Return all non-draft posts sorted newest-first (deterministic tie-break by id). */
export async function getPublishedPosts(): Promise<PostEntry[]> {
  const posts = await getCollection('posts', ({ data }) => !data.draft);
  return posts.sort((a, b) => {
    const diff = b.data.pubDate.valueOf() - a.data.pubDate.valueOf();
    return diff !== 0 ? diff : a.id.localeCompare(b.id);
  });
}

/** Format a Date as YYYY-MM-DD in UTC. */
export function formatDate(date: Date): string {
  return date.toISOString().slice(0, 10);
}

/** Estimate reading time in minutes for mixed CJK + English technical prose. */
export function estimateReadingTime(body: string | undefined): number {
  if (!body) return 1;
  const cleaned = body
    .replace(/```[\s\S]*?```/g, (block) => block.replace(/[^A-Za-z0-9_]+/g, ' '))
    .replace(/<[^>]+>/g, ' ');
  const cjkChars = (cleaned.match(/[\u4e00-\u9fff\u3400-\u4dbf]/g) ?? []).length;
  const latinWords = (
    cleaned
      .replace(/[\u4e00-\u9fff\u3400-\u4dbf]/g, ' ')
      .match(/[A-Za-z0-9_+-]+/g) ?? []
  ).length;
  const minutes = cjkChars / 320 + latinWords / 220;
  return Math.max(1, Math.round(minutes));
}

/** Aggregate published posts into sorted { tag, count } pairs. */
export function getTagCounts(posts: PostEntry[]): Array<{ tag: string; count: number }> {
  const counts = new Map<string, number>();
  for (const post of posts) {
    for (const rawTag of post.data.tags) {
      const tag = rawTag.trim();
      if (!tag) continue;
      counts.set(tag, (counts.get(tag) ?? 0) + 1);
    }
  }
  return [...counts.entries()]
    .map(([tag, count]) => ({ tag, count }))
    .sort((a, b) => b.count - a.count || a.tag.localeCompare(b.tag));
}
