import {modernFixture} from './work-mcp-modern.mjs';
import {compatibleFixture} from './work-mcp-compatible.mjs';
import {serve} from './local-service-status-mcp.mjs';
const samples={'plane.projects-page-summary':{results:[{private:'synthetic-only'}],count:1,total_count:1,next_page_results:false},'vikunja.projects-summary':[{id:1},{id:-1}],'vikunja.projects-v2-summary':{items:[{id:1},{id:-1}],page:1,per_page:20,total:1,total_pages:1}};
const read=async id=>{if(!Object.hasOwn(samples,id))throw Error('denied');return samples[id];};
await serve(process.stdin,process.stdout,process.argv[2]==='legacy'?compatibleFixture(read):modernFixture(read));
