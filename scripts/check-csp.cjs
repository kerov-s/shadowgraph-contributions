const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const { readFileSync, writeFileSync } = require('node:fs');
const { resolve } = require('node:path');
const { Script } = require('node:vm');

const update = process.argv[2] === '--update';
for (const filename of ['index.html', 'public/workspace.html']) {
  const file = resolve(__dirname, '..', filename);
  const html = readFileSync(file, 'utf8');
  const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
  assert.equal(scripts.length, 1, `${filename}: expected one inline bootstrap script`);
  const code = scripts[0][1].replace(/\r\n?/g, '\n');
  new Script(code, { filename });
  const expected = `'sha256-${createHash('sha256').update(code).digest('base64')}'`;
  const policy = /(?<=script-src 'self' )'sha256-[A-Za-z0-9+/=]+'(?= 'wasm-unsafe-eval';)/g;
  const matches = [...html.matchAll(policy)];
  assert.equal(matches.length, 1, `${filename}: expected one bootstrap hash in the policy`);
  if (update) writeFileSync(file, html.replace(policy, expected));
  else assert.equal(matches[0][0], expected, `${filename}: policy blocks the bootstrap script. Run node scripts/check-csp.cjs --update`);
}
console.log(update ? 'Updated both bootstrap hashes' : 'Both bootstrap scripts match their security policy');
