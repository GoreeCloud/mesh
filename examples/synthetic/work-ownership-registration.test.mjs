// SPDX-License-Identifier: Apache-2.0
import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

for (const name of ['test_work_ownership_registration.py', 'test_work_ownership_registration_recovery.py', 'test_work_ownership_registration_interruption.py', 'test_work_ownership_registration_authority.py', 'test_work_writer_barrier.py', 'test_work_writer_barrier_durable.py']) test('owner-local guarded registration offline contracts: '+name, () => {
  const script = fileURLToPath(new URL('../work-ownership/'+name, import.meta.url));
  const result = spawnSync('python3', ['-I', '-B', '-c',
    'import runpy,sys,pathlib; p=pathlib.Path(sys.argv[1]); sys.path.insert(0,str(p.parent)); sys.argv=[str(p)]; runpy.run_path(str(p),run_name="__main__")', script],
    { encoding: 'utf8', timeout: 30000, maxBuffer: 1024 * 1024 });
  assert.equal(result.status, 0, result.stderr || String(result.error || 'test runner failed'));
});
