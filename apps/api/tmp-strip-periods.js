'use strict';

const fs = require('fs');

for (const file of process.argv.slice(2)) {
  const src = fs.readFileSync(file, 'utf8');
  const next = src.split('\n').map((line) => {
    const trimmed = line.trim();
    const isComment = trimmed.startsWith('//')
      || trimmed.startsWith('*')
      || trimmed.startsWith('/*');
    if (!isComment) {
      return line;
    }
    return line.replace(/\.\s*$/, '');
  }).join('\n');
  if (next !== src) {
    fs.writeFileSync(file, next);
    console.log('stripped', file);
  }
}
