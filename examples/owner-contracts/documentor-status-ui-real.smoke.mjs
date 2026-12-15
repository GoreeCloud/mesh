// Actual GC UI source primitive smoke with a minimal DOM fixture, not browser QA.
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {realpathSync} from 'node:fs';
import {join,isAbsolute} from 'node:path';
import {pathToFileURL} from 'node:url';
import {renderDocumentorStatus,UI_SOURCE} from './documentor-status-view.mjs';
assert.equal(process.argv.length,3);
assert.ok(isAbsolute(process.argv[2]));
const source=realpathSync(process.argv[2]);
const git=(...args)=>spawnSync('/usr/bin/git',['-C',source,...args],{encoding:'utf8',timeout:3000,maxBuffer:4096});
const rev=git('rev-parse','HEAD'), clean=git('status','--porcelain','--untracked-files=all');
assert.equal(rev.status,0);assert.equal(rev.stdout.trim(),UI_SOURCE.ref);
assert.equal(clean.status,0);assert.equal(clean.stdout,'');
const ui=await import(pathToFileURL(join(source,'src/feedback.js')).href);
class Element {
  constructor(tag){this.tag=tag;this.attributes={};this.children=[];this.textContent='';}
  setAttribute(k,v){this.attributes[k]=String(v);}
  append(...children){this.children.push(...children);}
}
const doc={createElement:tag=>new Element(tag)};
const now=Date.parse('2026-12-09T00:00:05.000Z');
const ok={ok:true,kind:'synthetic_result',capabilityId:'documentor.metadata.status',evidence_status:'prototype',data:{state:'ok',observed_at:new Date(now).toISOString()}};
const valid=renderDocumentorStatus(ui,doc,ok,now);
assert.equal(valid.attributes['data-gc-state'],'healthy');
assert.equal(valid.children[1].textContent,'Synthetic metadata structure valid');
assert.equal(valid.children[0].attributes['aria-hidden'],'true');
const stale=renderDocumentorStatus(ui,doc,ok,now+5001);
assert.equal(stale.attributes.role,'status');
assert.equal(stale.attributes['data-gc-async-state'],'stale');
assert.match(stale.children[0].textContent,/stale/);
const denied=renderDocumentorStatus(ui,doc,{ok:false,error:{code:'denied'}},now);
assert.equal(denied.attributes.role,'status');
assert.equal(denied.attributes['data-gc-async-state'],'permission-denied');
assert.equal(denied.children[0].textContent,'Metadata status withheld');
const invalid=renderDocumentorStatus(ui,doc,{...ok,private:'secret'},now);
assert.equal(invalid.attributes['data-gc-async-state'],'unknown');
assert.equal(JSON.stringify(invalid).includes('secret'),false);
console.log('PASS pinned GC UI native feedback primitives with synthetic DOM; no browser or accessibility certification');
