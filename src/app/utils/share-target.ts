/** Web Share Target helpers. When Mise is installed as an app (Android Chrome), sharing a video
 *  link or file to it posts to /share-target; public/sw.js keeps a shared file in the cache below
 *  and opens /recipes/new?shared=1&url=…&text=…&file=1, where the editor picks it up. */

export const SHARE_CACHE = 'mise-share';
export const SHARED_FILE_KEY = '/shared-file';

/** The first web link in what another app shared (apps put it in url, text or title). */
export function findLink(...fields: (string | null | undefined)[]): string | null {
  for (const field of fields) {
    const match = (field ?? '').match(/https?:\/\/[^\s<>"']+/i);
    if (match) return match[0].replace(/[.,;:!?)\]]+$/, '');
  }
  return null;
}

/** The file shared to Mise, taken out of the cache so it is used once; null if none is there. */
export async function takeSharedFile(): Promise<File | null> {
  if (typeof caches === 'undefined') return null;
  try {
    const cache = await caches.open(SHARE_CACHE);
    const res = await cache.match(SHARED_FILE_KEY);
    if (!res) return null;
    await cache.delete(SHARED_FILE_KEY);
    const blob = await res.blob();
    const name = decodeURIComponent(res.headers.get('X-File-Name') || 'shared');
    return new File([blob], name, { type: res.headers.get('Content-Type') || blob.type });
  } catch {
    return null;
  }
}
