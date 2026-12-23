// Receives a reader's wig review and holds it for checking.
// Nothing is published from here: approved reviews are copied by hand into reviews.json.
// Needs a KV namespace bound to this Pages project under the name REVIEWS.

const clean = (v, max) => String(v == null ? '' : v).replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/g, '').trim().slice(0, max);
const json = (body, status) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' } });

export async function onRequestPost({ request, env }) {
  if (!env.REVIEWS) return json({ ok: false, error: 'not-set-up' }, 503);
  const origin = request.headers.get('Origin') || '';
  if (origin && !/^https:\/\/(www\.)?ottolinewigs\.co\.uk$/.test(origin) && !/\.pages\.dev$/.test(origin)) return json({ ok: false }, 403);
  if (Number(request.headers.get('Content-Length') || 0) > 20000) return json({ ok: false }, 413);

  let d;
  try { d = await request.json(); } catch (e) { return json({ ok: false }, 400); }
  if (clean(d.website, 10)) return json({ ok: true }, 200); // a robot filled in the hidden box: accept quietly and keep nothing

  const review = {
    handle: clean(d.handle, 120), product: clean(d.product, 120), rating: Number(d.rating),
    text: clean(d.text, 3000), name: clean(d.name, 40), place: clean(d.place, 60), colour: clean(d.colour, 60),
    worn: clean(d.worn, 40), email: clean(d.email, 120), own: !!d.own, consent: !!d.consent,
    received: new Date().toISOString(),
  };
  if (!review.handle || !review.product || !review.name || review.text.length < 30 || !review.own || !review.consent ||
      !Number.isInteger(review.rating) || review.rating < 1 || review.rating > 5) return json({ ok: false, error: 'incomplete' }, 400);

  // At most five reviews a day from one connection. Only a scrambled, one-day marker is kept, never the address itself.
  const ip = request.headers.get('CF-Connecting-IP') || 'unknown';
  const day = review.received.slice(0, 10);
  const hash = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(day + ip)))).map(b => b.toString(16).padStart(2, '0')).join('').slice(0, 24);
  const seen = Number(await env.REVIEWS.get('limit:' + hash) || 0);
  if (seen >= 5) return json({ ok: false, error: 'too-many' }, 429);
  await env.REVIEWS.put('limit:' + hash, String(seen + 1), { expirationTtl: 86400 });

  await env.REVIEWS.put('pending:' + review.received + ':' + hash.slice(0, 6), JSON.stringify(review));
  return json({ ok: true }, 200);
}

export const onRequestGet = () => json({ ok: false }, 405);
