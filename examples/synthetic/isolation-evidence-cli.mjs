// Bounded stdin-only CLI; no network, file writes, paths or raw evidence output.
import { evaluateEvidence, MAX_BYTES } from './isolation-evidence.mjs';
let size = 0;
const chunks = [];
try {
  for await (const chunk of process.stdin) {
    size += chunk.length;
    if (size > MAX_BYTES) throw new Error('size');
    chunks.push(chunk);
  }
  const result = evaluateEvidence(new TextDecoder('utf-8', { fatal: true }).decode(Buffer.concat(chunks)));
  console.log(JSON.stringify(result));
  process.exitCode = result.matched ? 0 : 1;
} catch {
  console.log(JSON.stringify({matched:false,reason:'invalid_input',productionReady:false}));
  process.exitCode = 1;
}
