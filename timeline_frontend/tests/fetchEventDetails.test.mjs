import test from 'node:test';
import assert from 'node:assert/strict';
import { fetchEventDetails } from '../src/utils/fetchEventDetails.js';

test('fetchEventDetails returns null for empty or short titles', async () => {
  assert.equal(await fetchEventDetails(''), null);
  assert.equal(await fetchEventDetails('ab'), null);
  assert.equal(await fetchEventDetails('!!!'), null);
});

test('fetchEventDetails returns direct Wikipedia summary and caches it', async () => {
  let calls = 0;
  globalThis.fetch = async (url) => {
    calls += 1;
    assert.match(url, /\/page\/summary\/Battle%20of%20Waterloo/);
    return {
      ok: true,
      json: async () => ({
        extract: 'Fought on 18 June 1815.',
        thumbnail: { source: 'https://img/thumb.jpg' },
        originalimage: { source: 'https://img/orig.jpg' },
        content_urls: { desktop: { page: 'https://en.wikipedia.org/wiki/Battle_of_Waterloo' } },
      }),
    };
  };

  const first = await fetchEventDetails('Battle of Waterloo');
  const second = await fetchEventDetails('  battle of waterloo  ');

  assert.equal(calls, 1);
  assert.deepEqual(first, second);
  assert.equal(first.summary, 'Fought on 18 June 1815.');
  assert.equal(first.thumbnail, 'https://img/thumb.jpg');
  assert.equal(first.pageUrl, 'https://en.wikipedia.org/wiki/Battle_of_Waterloo');
});

test('fetchEventDetails falls back to MediaWiki search when direct summary 404s', async () => {
  const requestedUrls = [];
  globalThis.fetch = async (url) => {
    requestedUrls.push(url);
    if (url.includes('/page/summary/Storming%20Bastille%20Paris')) {
      return { ok: false };
    }
    if (url.includes('action=query&list=search')) {
      return {
        ok: true,
        json: async () => ({
          query: { search: [{ title: 'Storming of the Bastille' }] },
        }),
      };
    }
    if (url.includes('/page/summary/Storming%20of%20the%20Bastille')) {
      return {
        ok: true,
        json: async () => ({
          extract: 'Occurred in Paris on 14 July 1789.',
          content_urls: { desktop: { page: 'https://en.wikipedia.org/wiki/Storming_of_the_Bastille' } },
        }),
      };
    }
    throw new Error(`Unexpected URL: ${url}`);
  };

  const result = await fetchEventDetails('Storming Bastille Paris');
  assert.equal(requestedUrls.length, 3);
  assert.equal(result.summary, 'Occurred in Paris on 14 July 1789.');
});

test('fetchEventDetails handles network errors gracefully', async () => {
  globalThis.fetch = async () => {
    throw new Error('Network failure');
  };

  const result = await fetchEventDetails('Nonexistent Historical Event XYZ');
  assert.equal(result, null);
});
