// Build a one-time sign-in link to the migration/dashboard module (Node.js 16+, no packages needed).
//   app.get('/go/transfer', (req, res) => res.redirect(moduleLink(req.user.id, req.user.name, req.user.roles, '/transfer')));
const crypto = require('crypto');

function b64(s) { return Buffer.from(s).toString('base64url'); }

function moduleLink(userId, name, roles, page = '/', theme) {
  const secret = process.env.MD_LINK_SECRET;    // the contents of secrets/link-secret
  const base = '/analytics';                    // base_path in config/settings.toml
  const payload = { sub: String(userId), name, roles, exp: Math.floor(Date.now() / 1000) + 120,
                    jti: crypto.randomBytes(16).toString('hex') };
  if (theme) payload.theme = theme;
  const head = b64(JSON.stringify({ alg: 'HS256', typ: 'JWT' }));
  const body = b64(JSON.stringify(payload));
  const sig = crypto.createHmac('sha256', secret).update(`${head}.${body}`).digest('base64url');
  return `${base}/auth?t=${head}.${body}.${sig}&next=${encodeURIComponent(base + page)}`;
}

module.exports = { moduleLink };
