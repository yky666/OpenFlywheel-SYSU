import assert from 'node:assert/strict';
import worker from './worker.mjs';

let origin;
const env = {
  ROUTING: {
    async get() { return origin; },
  },
};
const fixed = 'https://banzhi.example.workers.dev';
const request = (url, options = {}) => worker.fetch(new Request(url, options), env);
assert.equal((await request(fixed)).status, 503);
for (const invalid of ['https://example.com', 'https://tunnel.trycloudflare.com/path', 'https://tunnel.trycloudflare.com@evil.example']) {
  origin = invalid;
  assert.equal((await request(fixed)).status, 503);
}
origin = 'https://tunnel.trycloudflare.com';

const originalFetch = globalThis.fetch;
try {
  globalThis.fetch = async (forwarded) => {
    assert.equal(forwarded.url, 'https://tunnel.trycloudflare.com/api/upload?kind=scene');
    assert.equal(forwarded.method, 'POST');
    assert.equal(forwarded.headers.get('Cookie'), 'session=fixture');
    assert.equal(forwarded.headers.get('X-Forwarded-Proto'), 'https');
    assert.equal(forwarded.headers.get('X-Forwarded-Host'), 'banzhi.example.workers.dev');
    assert.equal(await forwarded.text(), 'binary-fixture');
    return new Response('result', {status: 201, headers: {'Set-Cookie': 'session=fixture; Secure; HttpOnly'}});
  };
  const upload = await request(fixed + '/api/upload?kind=scene', {
    method: 'POST', body: 'binary-fixture', headers: {Cookie: 'session=fixture'},
  });
  assert.equal(upload.status, 201);
  assert.equal(upload.headers.get('Set-Cookie'), 'session=fixture; Secure; HttpOnly');
  assert.equal(await upload.text(), 'result');
  globalThis.fetch = async (forwarded) => {
    assert.equal(forwarded.headers.get('Range'), 'bytes=0-3');
    return new Response('data', {status: 206, headers: {'Content-Range': 'bytes 0-3/100'}});
  };
  const range = await request(fixed + '/file?path=video.mp4', {headers: {Range: 'bytes=0-3'}});
  assert.equal(range.status, 206);
  assert.equal(range.headers.get('Content-Range'), 'bytes 0-3/100');
  globalThis.fetch = async () => new Response(null, {status: 302, headers: {Location: origin + '/login'}});
  assert.equal((await request(fixed)).headers.get('Location'), fixed + '/login');
  globalThis.fetch = async () => { throw new Error('offline'); };
  assert.equal((await request(fixed)).status, 502);
} finally {
  globalThis.fetch = originalFetch;
}
console.log('Fixed ingress origin validation, forwarding, upload, cookie, Range and reconnect checks passed');
