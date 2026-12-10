// Explicit local smoke with byte-pinned reviewed GC UI source. Never runs live delivery.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createHash} from "node:crypto";
import {spawnSync} from "node:child_process";
import {resolve} from "node:path";
import {pathToFileURL,fileURLToPath} from "node:url";
const root=resolve(process.argv[2]||"");
const pins={"src/support-draft.js":"7754950e3e7a516f20503e81b7a4b4ad41dc9dc7ec0932d7b49f1e0ed58d6c90","lab/private-support-delivery.js":"35b09a90a9ca449fa0777ea2cda2d89618917f46d85549ac7c9b5e7bdef6b16b"};
for(const [path,sha] of Object.entries(pins))assert.equal(createHash("sha256").update(readFileSync(resolve(root,path))).digest("hex"),sha);
const {createSupportDraft}=await import(pathToFileURL(resolve(root,"src/support-draft.js")).href);
const {createPrivateSupportDelivery}=await import(pathToFileURL(resolve(root,"lab/private-support-delivery.js")).href);
for(const kind of ["bug-report","feature-request","feedback"]){
  for(const mode of ["accepted","lost","denied","forged"]){
    const draft=createSupportDraft(kind);
    draft.update({summary:"Synthetic "+kind,description:"Synthetic description"});
    let output,confirmed,invocations=0;
    const controller=createPrivateSupportDelivery({
      draft,destination:{id:"private-support",label:"Synthetic private support",visibility:"private"},
      createRequestId:()=>"synthetic-request",authorize:async()=>true,
      send:async envelope=>{
        assert.strictEqual(envelope,confirmed);
        invocations++;
        const child=spawnSync("python3",["-B",fileURLToPath(new URL("./synthetic_bridge.py",import.meta.url)),mode],{input:JSON.stringify(envelope),encoding:"utf8",timeout:5000,maxBuffer:65536});
        assert.equal(child.status,0,child.stderr);
        output=JSON.parse(child.stdout);
        if(output.status!=="accepted")throw Error("Synthetic owner did not return acceptance");
        return output;
      },
      verifyReceipt:async(receipt,envelope)=>output?.status==="accepted"&&envelope===confirmed&&JSON.stringify(receipt)===JSON.stringify(output)
    });
    confirmed=controller.prepare(draft.preview());
    assert.equal(invocations,0);
    const outcome=await controller.confirm(confirmed);
    assert.equal(invocations,1);
    assert.ok(output,"Bridge must actually complete");
    if(mode==="accepted"){assert.equal(outcome.status,"accepted");assert.match(outcome.reference,/^[a-f0-9]{48}$/);assert.equal(outcome.reference,output.reference);}
    else{assert.equal(outcome.status,"uncertain");assert.equal(outcome.reference,undefined);if(mode==="lost")assert.deepEqual(output,{status:"uncertain",reconciled:true,deliveries:1});else assert.equal(output.deliveries,mode==="denied"?0:1);}
    await assert.rejects(controller.confirm(confirmed));
    console.log(kind+" / "+mode+" passed");
  }
}
