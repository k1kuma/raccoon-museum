import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createVisitorPreference } from '../src/lib/visitor-preference.mjs';

function fixture({ blockedCookie = false, blockedStorage = false, basePath = '/raccoon-museum' } = {}) {
  const cookies = new Map(), data = new Map(), writes = [];
  const document = {
    get cookie() { return [...cookies].map(([k,v]) => `${k}=${v}`).join('; '); },
    set cookie(value) {
      if (blockedCookie) throw Error('blocked');
      writes.push(value);
      const [item] = value.split(';');
      const index = item.indexOf('=');
      const k = item.slice(0, index), v = item.slice(index + 1);
      if (value.includes('Max-Age=0')) cookies.delete(k);
      else cookies.set(k, v);
    },
  };
  const storage = () => {
    if (blockedStorage) throw Error('blocked');
    return {
      getItem: (key) => data.get(key) ?? null,
      setItem: (key, value) => data.set(key, value),
      removeItem: (key) => data.delete(key),
    };
  };
  const preference = () => createVisitorPreference({ document, storage, basePath, secure: true });
  return { preference, data, cookies, writes };
}

test('explicit choice persists and anonymous reset clears preference', () => {
  const f = fixture();
  assert.equal(f.preference().read(['one']), '');
  assert.equal(f.writes.length, 0);
  f.preference().write('one');
  assert.match(f.writes[0], /Path=\/raccoon-museum\/; Max-Age=15552000; SameSite=Lax; Secure/);
  assert.equal(f.preference().read(['one', 'two']), 'one');
  f.preference().write('');
  assert.equal(f.preference().read(['one']), '');
  assert.equal(f.data.has('ffm-me'), false);
  assert.equal(f.cookies.size, 0);
});

test('migrates the existing selection and disregards stale manager IDs', () => {
  const f = fixture();
  f.data.set('ffm-me', 'one');
  assert.equal(f.preference().read(['one']), 'one');
  assert.equal(f.cookies.size, 1);
  assert.equal(f.preference().read(['two']), '');
  assert.equal(f.cookies.size, 0);
});

test('works when either cookies or browser storage is unavailable', () => {
  for (const options of [{ blockedCookie: true }, { blockedStorage: true }]) {
    const f = fixture(options);
    f.preference().write('one');
    assert.equal(f.preference().read(['one']), 'one');
    f.preference().write('');
    assert.equal(f.preference().read(['one']), '');
  }
  const f = fixture({ blockedCookie: true, blockedStorage: true });
  f.preference().write('one');
  assert.equal(f.preference().read(['one']), '');
});

test('other museum paths do not reuse legacy preference', () => {
  const f = fixture({ basePath: '/another-museum' });
  f.data.set('ffm-me', 'one');
  assert.equal(f.preference().read(['one']), '');
  f.preference().write('two');
  assert.equal(f.preference().read(['one','two']), 'two');
  assert.equal(f.data.get('ffm-me'), 'one');
});

test('fallback does not resurrect an expired cookie selection', () => {
  const f = fixture();
  f.preference().write('one');
  f.cookies.clear(); // browser expiry
  const key = 'ffm-me:/raccoon-museum/';
  const saved = JSON.parse(f.data.get(key));
  saved.expires = Date.now() - 1;
  f.data.set(key, JSON.stringify(saved));
  assert.equal(f.preference().read(['one']), '');
  assert.equal(f.data.has('ffm-me'), false);
});
