'use strict';

const { execSync } = require('child_process');
const fs = require('fs');
const path = require('path');

const root = path.resolve(__dirname, '..', '..');
const files = process.argv.slice(2);

function strip(src) {
  let out = '';
  let i = 0;
  while (i < src.length) {
    if (src.startsWith('/*', i)) {
      const end = src.indexOf('*/', i + 2);
      i = end === -1 ? src.length : end + 2;
      continue;
    }
    if (src.startsWith('//', i)) {
      const end = src.indexOf('\n', i);
      i = end === -1 ? src.length : end;
      continue;
    }
    const quote = src[i];
    if (quote === '\'' || quote === '"' || quote === '`') {
      out += quote;
      i += 1;
      while (i < src.length) {
        if (src[i] === '\\') {
          out += src.slice(i, i + 2);
          i += 2;
          continue;
        }
        out += src[i];
        if (src[i] === quote) {
          i += 1;
          break;
        }
        i += 1;
      }
      continue;
    }
    out += src[i];
    i += 1;
  }
  return out.replace(/[ \t]+$/gm, '').replace(/\n{2,}/g, '\n').trim();
}

let failed = 0;
for (const f of files) {
  const abs = path.join(root, f);
  const now = fs.readFileSync(abs, 'utf8');
  const old = execSync(`git show HEAD:${f.replace(/\\/g, '/')}`, { cwd: root, encoding: 'utf8' });
  const same = strip(now) === strip(old);
  if (!same) {
    failed += 1;
    const a = strip(now).split('\n');
    const b = strip(old).split('\n');
    console.log('CHANGED', f);
    const max = Math.max(a.length, b.length);
    let shown = 0;
    for (let n = 0; n < max && shown < 12; n += 1) {
      if (a[n] !== b[n]) {
        console.log(' NOW', n + 1, a[n]);
        console.log(' OLD', n + 1, b[n]);
        shown += 1;
      }
    }
  }
  nodeCheck(abs);
}
console.log(failed === 0 ? 'ALL_CODE_OK' : `CHANGED_FILES ${failed}`);

function nodeCheck(abs) {
  execSync(`node --check "${abs}"`, { stdio: 'inherit' });
}
