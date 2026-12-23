// Explicit local smoke with byte-pinned reviewed GC UI source. Never runs live delivery.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createHash} from "node:crypto";
import {spawnSync} from "node:child_process";
import {resolve} from "node:path";
import {pathToFileURL,fileURLToPath} from "node:url";
const root=resolve(process.argv[2]||"");
const pins={"lab/support-draft.js":"5e0eafb37902f3cc14460f84227f1c461b3b6525df4043d7ca66165910d67a13","lab/private-support-delivery.js":"08734e3fea6b3d385ca58c7a78c131924a578d24b2668a73ccaf412a98c8c005"};
for(const [path,sha] of Object.entries(pins))assert.equal(createHash("sha256").update(readFileSync(resolve(root,path))).digest("hex"),sha);
const {createSupportDraft}=await import(pathToFileURL(resolve(root,"lab/support-draft.js")).href);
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
