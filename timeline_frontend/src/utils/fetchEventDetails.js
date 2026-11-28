/**
 * Fetches enrichment data for an event from Wikipedia REST API,
 * falling back to MediaWiki search when the event title isn't an exact page title.
 */
const WIKI_API = 'https://en.wikipedia.org/api/rest_v1';
const WIKI_SEARCH_API = 'https://en.wikipedia.org/w/api.php';

const cache = new Map();

async function fetchSummaryByTitle(pageTitle) {
  const encoded = encodeURIComponent(pageTitle);
  const resp = await fetch(`${WIKI_API}/page/summary/${encoded}`, {
    headers: { 'User-Agent': 'ChronoMind/3.0' }
  });
  if (!resp.ok) return null;
  return resp.json();
}

async function searchBestTitle(query) {
  const params = new URLSearchParams({
    action: 'query',
    list: 'search',
    srsearch: query,
    srlimit: '1',
    format: 'json',
    origin: '*',
  });
  const resp = await fetch(`${WIKI_SEARCH_API}?${params.toString()}`);
  if (!resp.ok) return null;
  const data = await resp.json();
  return data?.query?.search?.[0]?.title || null;
}

export async function fetchEventDetails(title) {
  if (!title || title.length < 3) return null;

  const cacheKey = title.toLowerCase().trim();
  if (cache.has(cacheKey)) return cache.get(cacheKey);

  const searchTerm = title
    .replace(/[^a-zA-Z0-9\s]/g, '')
    .split(/\s+/)
    .slice(0, 5)
    .join(' ')
    .trim();

  if (!searchTerm) return null;

  try {
    let data = await fetchSummaryByTitle(searchTerm);
    if (!data) {
      const matchedTitle = await searchBestTitle(searchTerm);
      if (matchedTitle) {
        data = await fetchSummaryByTitle(matchedTitle);
      }
    }

    if (!data) {
      cache.set(cacheKey, null);
      return null;
    }

    const result = {
      summary: data.extract || null,
      thumbnail: data.thumbnail?.source || null,
      originalImage: data.originalimage?.source || null,
      pageUrl: data.content_urls?.desktop?.page || null,
    };

    cache.set(cacheKey, result);
    return result;
  } catch {
    return null;
  }
}
