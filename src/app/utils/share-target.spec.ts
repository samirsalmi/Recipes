import { findLink } from './share-target';

describe('findLink', () => {
  it('takes the first link from whichever field has one', () => {
    expect(findLink(null, 'Look at this https://www.tiktok.com/@chef/video/123?is_from_webapp=1 yum', 'Title')).toBe(
      'https://www.tiktok.com/@chef/video/123?is_from_webapp=1',
    );
    expect(findLink('https://youtu.be/dQw4w9WgXcQ', 'other https://example.com')).toBe('https://youtu.be/dQw4w9WgXcQ');
  });

  it('drops trailing punctuation and finds nothing in plain text', () => {
    expect(findLink('', 'Recipe: https://example.com/tart).')).toBe('https://example.com/tart');
    expect(findLink('', 'no link here', undefined)).toBeNull();
  });
});
