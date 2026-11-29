const fs = require('node:fs');
const path = require('node:path');

const value = process.argv[2];
let endpoint = '';
if (value !== '--off') {
  if (!value) throw new Error('Pass the HTTPS endpoint ending in /chat, or --off.');
  const url = new URL(value);
  if (url.protocol !== 'https:' || url.username || url.password || url.search || url.hash || url.pathname !== '/chat') {
    throw new Error('Expected an HTTPS endpoint ending in /chat, without credentials or query parameters.');
  }
  endpoint = url.href;
}

const root = path.resolve(__dirname, '..');
for (const file of ['index.html', 'public/workspace.html']) {
  const target = path.join(root, file);
  let html = fs.readFileSync(target, 'utf8');
  const marker = /<meta name="synapse-cloud-chat" content="([^"]*)">/;
  const current = html.match(marker);
  if (!current) throw new Error('Cloud chat configuration marker missing: ' + file);
  const removeOrigin = current[1] ? new URL(current[1]).origin : '';
  html = html.replace(marker, `<meta name="synapse-cloud-chat" content="${endpoint}">`);
  html = html.replace(/(connect-src) ([^;]+);/, (_, directive, entries) => {
    const origins = entries.split(/\s+/).filter(entry => entry && entry !== removeOrigin);
    if (endpoint) origins.push(new URL(endpoint).origin);
    return `${directive} ${[...new Set(origins)].join(' ')};`;
  });
  fs.writeFileSync(target, html);
}
