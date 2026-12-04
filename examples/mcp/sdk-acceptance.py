import anyio, json, importlib.metadata
from mcp import Client, StdioServerParameters
NAMES=['plane.projects-page-summary.v1','vikunja.projects-summary.v1','vikunja.projects-v2-summary.v1']
async def main():
 print('Official Python SDK',importlib.metadata.version('mcp'),flush=True)
 for mode,version in [('modern','2026-07-28'),('legacy','2025-11-25')]:
  async with Client(StdioServerParameters(command='/node',args=['/test/source/sdk-fixture.mjs',mode],env={'PATH':'/usr/bin:/bin','HOME':'/tmp'}),read_timeout_seconds=10) as c:
   assert c.protocol_version==version,(mode,c.protocol_version)
   tools=(await c.list_tools()).tools
   assert [x.name for x in tools]==NAMES
   for n in NAMES:
    r=await c.call_tool(n,{})
    assert not r.is_error,(mode,n)
    data=json.loads(r.content[0].text); assert data['operation']==n.removesuffix('.v1'); assert 'synthetic-only' not in r.content[0].text
   print('PASS official SDK',mode,version,'3 fixed tools',flush=True)
anyio.run(main)
