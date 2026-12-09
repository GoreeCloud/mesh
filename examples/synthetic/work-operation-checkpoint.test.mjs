// SPDX-License-Identifier: Apache-2.0
import test from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
test('authenticated checkpoint and independent anchor fixture',()=>{
 const script=fileURLToPath(new URL('../work-ownership/test_work_operation_checkpoint.py',import.meta.url));
 const result=spawnSync('python3',['-B',script],{encoding:'utf8',timeout:30000,maxBuffer:1024*1024});
 assert.equal(result.status,0,result.stderr||String(result.error||'test runner failed'));
});
