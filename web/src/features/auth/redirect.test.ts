import { getSafeRedirect } from './redirect';

describe('getSafeRedirect', () => {
  it.each([
    ['/orders?id=1', '/orders?id=1'],
    ['/archive#top', '/archive#top'],
    [null, '/'],
    [undefined, '/'],
    ['', '/'],
    ['https://evil.com', '/'],
    ['//evil.com', '/'],
    ['/\\evil.com', '/'],
    ['/orders\\evil.com', '/'],
    ['/\t//evil.com', '/'],
    ['/\r\n//evil.com', '/'],
    ['/orders\x00?id=1', '/'],
    ['/orders\x7f', '/'],
    ['/login', '/'],
    ['/login?redirect=/archive', '/'],
    ['/login/', '/'],
    ['/register', '/'],
    ['/register?next=/settings', '/'],
  ])('%s -> %s', (input, expected) => {
    expect(getSafeRedirect(input)).toBe(expected);
  });
});
