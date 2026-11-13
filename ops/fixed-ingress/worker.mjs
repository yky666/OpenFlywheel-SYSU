function validOrigin(value) {
  return typeof value === 'string' && /^https:\/\/[a-z0-9-]+\.trycloudflare\.com$/.test(value);
}

function message(text, status) {
  return new Response(text, {status, headers: {'Cache-Control': 'no-store'}});
}

export default {
  async fetch(request, env) {
    const incoming = new URL(request.url);
    const origin = await env.ROUTING.get('upstream', {cacheTtl: 60});
    if (!validOrigin(origin)) return message('Platform ingress is being configured', 503);
    const upstream = new URL(request.url);
    upstream.protocol = 'https:';
    upstream.host = new URL(origin).host;
    const headers = new Headers(request.headers);
    headers.delete('Host');
    headers.set('X-Forwarded-Host', incoming.host);
    headers.set('X-Forwarded-Proto', 'https');
    const forwarded = new Request(upstream, new Request(request, {headers, redirect: 'manual'}));
    let response;
    try {
      response = await fetch(forwarded, {cf: {cacheEverything: false, cacheTtl: 0}});
    } catch {
      return message('Platform tunnel is reconnecting', 502);
    }
    const resultHeaders = new Headers(response.headers);
    resultHeaders.set('Cache-Control', 'no-store');
    const location = resultHeaders.get('Location');
    if (location) {
      const redirect = new URL(location, upstream);
      if (redirect.origin === origin) {
        redirect.protocol = incoming.protocol;
        redirect.host = incoming.host;
        resultHeaders.set('Location', redirect.href);
      }
    }
    // Preserve streaming bodies, Range responses and authentication cookies.
    return new Response(response.body, {
      status: response.status,
      statusText: response.statusText,
      headers: resultHeaders,
    });
  },
};
