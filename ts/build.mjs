import { build } from 'esbuild';
import { createHash } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
// PoA executes a script in V8; Node APIs are used only by this build step.
await build({entryPoints:['src/scenarios.ts'], bundle:true, platform:'neutral',
  target:'es2022', format:'iife', globalName:'BrainaryTests',
  external:['brainary:sys'], outfile:'dist/adapter.js'});
const files = ['src/scenarios.ts','package.json','package-lock.json','tsconfig.json','build.mjs'];
const hashes = {};
for (const file of files) hashes[file] = createHash('sha256').update(await readFile(file)).digest('hex');
hashes['dist/adapter.js'] = createHash('sha256').update(await readFile('dist/adapter.js')).digest('hex');
await writeFile('dist/build.json', JSON.stringify(hashes, null, 2));
