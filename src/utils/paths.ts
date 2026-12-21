const rawBase = import.meta.env.BASE_URL || '/';

/** Normalized base prefix with leading and trailing slashes (e.g. "/" or "/blog/"). */
export const BASE_PATH = rawBase.endsWith('/') ? rawBase : `${rawBase}/`;

/** Prefix an internal site path with Astro's configured `base`. */
export function withBase(path: string): string {
  if (/^(?:[a-z]+:)?\/\//i.test(path) || path.startsWith('#') || path.startsWith('mailto:')) {
    return path;
  }
  const clean = path.replace(/^\/+/, '');
  return clean ? `${BASE_PATH}${clean}` : BASE_PATH;
}

/** Strip the configured `base` prefix from a request pathname for route matching. */
export function stripBase(pathname: string): string {
  if (BASE_PATH === '/') {
    return pathname || '/';
  }
  const baseNoSlash = BASE_PATH.slice(0, -1);
  if (pathname === baseNoSlash || pathname === BASE_PATH) {
    return '/';
  }
  if (pathname.startsWith(BASE_PATH)) {
    return `/${pathname.slice(BASE_PATH.length)}`;
  }
  return pathname || '/';
}

/** Return true if the current pathname matches a navigation section route. */
export function isNavActive(pathname: string, navPath: string): boolean {
  const current = stripBase(pathname).replace(/\/+$/, '') || '/';
  const target = navPath.replace(/\/+$/, '') || '/';
  if (target === '/') {
    return current === '/';
  }
  return current === target || current.startsWith(`${target}/`);
}

/** Resolve a site-relative path against `site` and `base` into an absolute URL string. */
export function toAbsoluteUrl(path: string, site?: URL | string): string {
  const origin = site ? new URL(site).origin : 'https://getupandwashits.github.io';
  return new URL(withBase(path), origin).toString();
}
