// KothaBot webhook check: the body of the "Verify signature" Code node ("Run Once for All Items").
// Throws unless the request was signed by the KothaBot backend with the shared secret and is
// fresh; otherwise passes the parsed event on. Nothing in a workflow may read the request before
// this node (the generator wires it directly after the webhook, and a test enforces that).
// Signature: X-KothaBot-Signature = "v1=" + HMAC-SHA256(secret, `${timestamp}.${rawBody}`).
// No require('crypto'): n8n's Code node sandbox disallows built-in modules unless the operator sets
// NODE_FUNCTION_ALLOW_BUILTIN, and we cannot count on that. So HMAC-SHA256 is spelled out below;
// a test checks it against the backend's Python hmac.
const K = new Uint32Array([
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
]);

function sha256(bytes) {
  const h = new Uint32Array([
    0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
  ]);
  const padded = new Uint8Array(((bytes.length + 9 + 63) >> 6) << 6);
  padded.set(bytes);
  padded[bytes.length] = 0x80;
  const view = new DataView(padded.buffer);
  view.setUint32(padded.length - 8, Math.floor((bytes.length * 8) / 0x100000000));
  view.setUint32(padded.length - 4, (bytes.length * 8) >>> 0);
  const w = new Uint32Array(64);
  const rotr = (x, n) => (x >>> n) | (x << (32 - n));
  for (let off = 0; off < padded.length; off += 64) {
    for (let i = 0; i < 16; i++) w[i] = view.getUint32(off + i * 4);
    for (let i = 16; i < 64; i++) {
      const s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
      const s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
      w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
    }
    let [a, b, c, d, e, f, g, hh] = h;
    for (let i = 0; i < 64; i++) {
      const t1 = (hh + (rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + w[i]) >>> 0;
      const t2 = ((rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) >>> 0;
      hh = g; g = f; f = e; e = (d + t1) >>> 0; d = c; c = b; b = a; a = (t1 + t2) >>> 0;
    }
    [a, b, c, d, e, f, g, hh].forEach((v, i) => { h[i] = (h[i] + v) >>> 0; });
  }
  const out = new Uint8Array(32);
  const outView = new DataView(out.buffer);
  h.forEach((v, i) => outView.setUint32(i * 4, v));
  return out;
}

function hmacSha256Hex(key, message) {
  let k = Buffer.from(key, 'utf8');
  if (k.length > 64) k = Buffer.from(sha256(k));
  const inner = new Uint8Array(64);
  const outer = new Uint8Array(64);
  for (let i = 0; i < 64; i++) {
    const kb = i < k.length ? k[i] : 0;
    inner[i] = kb ^ 0x36;
    outer[i] = kb ^ 0x5c;
  }
  const msg = Buffer.from(message, 'utf8');
  const innerHash = sha256(Buffer.concat([inner, msg]));
  return Buffer.from(sha256(Buffer.concat([outer, innerHash]))).toString('hex');
}

// Compare without stopping at the first differing character.
function sameString(a, b) {
  let diff = a.length ^ b.length;
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    diff |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  }
  return diff === 0;
}

// Paste the same value as the backend's N8N_WEBHOOK_SECRET. Self-hosted n8n that allows env
// access in nodes can set KOTHABOT_WEBHOOK_SECRET instead. The placeholder never matches.
let secret = 'PASTE_N8N_WEBHOOK_SECRET_HERE';
try {
  if ($env.KOTHABOT_WEBHOOK_SECRET) secret = $env.KOTHABOT_WEBHOOK_SECRET;
} catch (e) {
  // env access is blocked in this n8n: use the pasted value
}

const headers = $input.first().json.headers || {};
const timestamp = String(headers['x-kothabot-timestamp'] || '');
const signature = String(headers['x-kothabot-signature'] || '');
// The signature covers the exact bytes the backend sent, so use the raw body, not parsed JSON.
const body = (await this.helpers.getBinaryDataBuffer(0, 'data')).toString('utf8');

const expected = 'v1=' + hmacSha256Hex(secret, `${timestamp}.${body}`);
const fresh = Math.abs(Date.now() / 1000 - Number(timestamp)) <= 300;
if (!(sameString(expected, signature) && fresh)) {
  throw new Error('Bad or stale KothaBot signature');
}
return [{ json: JSON.parse(body) }];
