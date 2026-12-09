package main

import (
 "context"
 "encoding/json"
 "fmt"
 "os"
 "strings"
 "time"

 "github.com/modelcontextprotocol/go-sdk/mcp"
)
const protocol="2026-07-28"
func check(ok bool, label string) { if !ok { panic(label) } }
func must(err error, label string) { check(err==nil,label) }
func invoke(ctx context.Context,s *mcp.ClientSession,name string,args map[string]any)(map[string]any,error){
 r,e:=s.CallTool(ctx,&mcp.CallToolParams{Name:name,Arguments:args})
 if e!=nil || r==nil || r.IsError || len(r.Content)!=1 {return nil,fmt.Errorf("tool unavailable")}
 t,ok:=r.Content[0].(*mcp.TextContent)
 if !ok {return nil,fmt.Errorf("unexpected result")}
 var d map[string]any
 if json.Unmarshal([]byte(t.Text),&d)!=nil || len(t.Text)>4096 {return nil,fmt.Errorf("bad result")}
 for _,k:=range []string{"account_id","token","commit","url","id"} {
  if strings.Contains(t.Text,"\""+k+"\""){return nil,fmt.Errorf("private field")}
 }
 return d,nil
}
func main(){
 ctx,cancel:=context.WithTimeout(context.Background(),100*time.Second);defer cancel()
 c:=mcp.NewClient(&mcp.Implementation{Name:"goreecloud-pages-sdk-qualification",Version:"1"},&mcp.ClientOptions{Capabilities:&mcp.ClientCapabilities{}})
 s,e:=c.Connect(ctx,&mcp.IOTransport{Reader:os.Stdin,Writer:os.Stdout,MaxLineLength:16384},&mcp.ClientSessionOptions{ProtocolVersion:protocol})
 must(e,"SDK connection refused")
 check(s.InitializeResult().ProtocolVersion==protocol,"wrong protocol")
 check(s.InitializeResult().ServerInfo!=nil&&s.InitializeResult().ServerInfo.Name=="goreecloud-pages-reader","wrong server")
 disc,e:=s.Discover(ctx,nil);must(e,"rediscovery failed")
 check(len(disc.SupportedVersions)==1&&disc.SupportedVersions[0]==protocol,"wrong discover version")
 tools,e:=s.ListTools(ctx,nil);must(e,"list failed")
 names:=[]string{"pages_account_status","pages_project_status","pages_production_history","pages_preview_history","pages_domain_status"}
 check(len(tools.Tools)==len(names),"wrong tool count")
 found:=map[string]bool{};for _,t:=range tools.Tools{found[t.Name]=true}
 for _,n:=range names{check(found[n],"missing tool")}
 fmt.Fprintln(os.Stderr,"PASS SDK discovery and five fixed tools")
 for _,n:=range names{
  d,e:=invoke(ctx,s,n,map[string]any{});must(e,"read failed: "+n)
  switch n{
  case "pages_account_status":check(d["authenticated_pages_read"]==true,"account unavailable")
  case "pages_project_status":check(d["project"]=="goreecloud-website"&&d["production_branch"]=="main","project mismatch")
  case "pages_production_history","pages_preview_history":
   rows,ok:=d["items"].([]any);check(ok&&len(rows)<=5,"history bound")
   want:="production";if n=="pages_preview_history"{want="preview"};check(d["environment"]==want,"wrong environment")
  case "pages_domain_status":_,ok:=d["status_counts"].(map[string]any);check(ok,"domain counts")
  }
  fmt.Fprintln(os.Stderr,"PASS SDK read",n)
 }
 for _,t:=range []struct{name string;args map[string]any}{
  {"pages_deploy",map[string]any{}},{"pages_account_status",map[string]any{"command":"id"}},{"pages_project_status",map[string]any{"project":"other"}},{"pages_production_history",map[string]any{"page":2}},
 }{_,e:=invoke(ctx,s,t.name,t.args);check(e!=nil,"unexpected authorization")}
 _,e=s.ListTools(ctx,&mcp.ListToolsParams{Meta:mcp.Meta{"io.modelcontextprotocol/protocolVersion":"2025-11-25"}});check(e!=nil,"wrong version accepted")
 _,e=invoke(ctx,s,names[0],map[string]any{});must(e,"session did not recover")
 fmt.Fprintln(os.Stderr,"PASS five denials and continued read")
 must(s.Close(),"session close failed")
 fmt.Fprintln(os.Stderr,"PAGES_SDK_READONLY_PASS")
}
