// A display preference only; never interpret the selected ID as authentication.
const LEGACY_KEY = 'ffm-me';
const MAX_AGE = 180 * 24 * 60 * 60;

export function createVisitorPreference({ document: doc, storage, basePath, secure, now = Date.now }) {
  const path = basePath.replace(/\/?$/, '/');
  const key = `ffm-me:${path}`;
  const cookieName = `ffm-me-${encodeURIComponent(path)}`;
  // Existing installations saved the current Raccoons preference under this key.
  const legacy = path === '/raccoon-museum/';

  function readCookie() {
    try {
      const item = doc.cookie.split(';').map((v) => v.trim())
        .find((v) => v.startsWith(cookieName + '='));
      return item === undefined ? null : decodeURIComponent(item.slice(cookieName.length + 1));
    } catch { return null; }
  }
  function readStorage() {
    try {
      const store = storage();
      const raw = store?.getItem(key);
      if (raw != null) {
        const saved = JSON.parse(raw);
        if (typeof saved.id === 'string' && saved.expires > now()) return saved.id;
        write('');
        return '';
      }
      return (legacy ? store?.getItem(LEGACY_KEY) : null) ?? '';
    } catch { return ''; }
  }
  function write(id) {
    try {
      doc.cookie = `${cookieName}=${encodeURIComponent(id)}; Path=${path}; Max-Age=${id ? MAX_AGE : 0}; SameSite=Lax${secure ? '; Secure' : ''}`;
    } catch { /* Browser may disallow cookies. */ }
    try {
      const store = storage();
      if (id) store?.setItem(key, JSON.stringify({ id, expires: now() + MAX_AGE * 1000 }));
      else store?.removeItem(key);
      if (legacy) {
        if (id) store?.setItem(LEGACY_KEY, id);
        else store?.removeItem(LEGACY_KEY);
      }
    } catch { /* Browser may disallow local storage. */ }
  }
  return {
    read(validIds) {
      const cookie = readCookie();
      const id = cookie ?? readStorage();
      if (!id || !validIds.includes(id)) {
        if (id) write('');
        return '';
      }
      // Migrate a previously elected browser preference; no cookie for new guests.
      if (cookie === null) {
        try { if (!storage()?.getItem(key)) write(id); } catch {}
      }
      return id;
    },
    write,
  };
}

export function visitorPreference() {
  return createVisitorPreference({
    document,
    storage: () => window.localStorage,
    basePath: import.meta.env.BASE_URL,
    secure: window.location.protocol === 'https:',
  });
}
