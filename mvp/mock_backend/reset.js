import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const statePath = path.join(path.dirname(fileURLToPath(import.meta.url)), 'fixtures', 'state.json');
try {
  fs.unlinkSync(statePath);
  console.log('Mock state reset — server will reseed from seed.js on next start.');
} catch {
  console.log('No persisted state found — already at seed.');
}
