using System;
using System.IO;
using System.Threading;
using System.Diagnostics;
using System.Windows.Forms;
using System.Web.Script.Serialization;
using System.Collections.Generic;

class Test {
 public static string Folder=Path.Combine(Environment.CurrentDirectory,"sandbox-downloads");
 public static string Profile=Path.Combine(Environment.CurrentDirectory,"sandbox-profile");
 public static string Url;
 public static long Timeout=180000;
 static DialogResult decision=DialogResult.Yes;
 static int prompt;
 static Action alter;
 static Dictionary<string,object> result;
 static int count;
 static string inbox=Path.Combine(Profile,"music-inbox");
 public static DialogResult Decide(Form f,string message,string title,MessageBoxButtons buttons,MessageBoxIcon icon,MessageBoxDefaultButton focus) {
  Assert(!message.Contains(Folder)&&message.Contains(".mp3")&&focus==MessageBoxDefaultButton.Button2,"privacy or default");
  Assert(!Directory.Exists(inbox)||Directory.GetFiles(inbox).Length==count,"early content copy");
  prompt++;
  if(alter!=null)alter();
  return decision;
 }
 static void Assert(bool ok,string what){if(!ok)throw new Exception(what);}
 static void Reply(object o) {
  var s=new JavaScriptSerializer();result=s.Deserialize<Dictionary<string,object>>(s.Serialize(o));
  Console.WriteLine("reply "+result["status"]);
 }
 static void Delay(int ms){
  Stopwatch clock=Stopwatch.StartNew();while(clock.ElapsedMilliseconds<ms){Application.DoEvents();Thread.Sleep(10);}
 }
 static void WaitFor(string status){
  Stopwatch clock=Stopwatch.StartNew();while(clock.ElapsedMilliseconds<4000&&result==null)Delay(20);
  Assert(result!=null&&(string)result["status"]==status,"expected "+status);
 }
 static string Drop(string name) {
  var f=Path.Combine(Folder,name);
  File.WriteAllText(f,"ID3UnitTestDemo");
  return f;
 }
 [System.Runtime.InteropServices.DllImport("kernel32.dll", CharSet=System.Runtime.InteropServices.CharSet.Unicode,SetLastError=true)]
 static extern Microsoft.Win32.SafeHandles.SafeFileHandle CreateFile(string path,uint access,FileShare share,IntPtr sa,FileMode mode,uint flags,IntPtr template);
 static void Tag(string path, string body) {
  using(var handle=CreateFile(path+":Zone.Identifier",0x40000000u,FileShare.Read,IntPtr.Zero,FileMode.Create,0,IntPtr.Zero)){
   Assert(!handle.IsInvalid,"cannot create ADS");
   using(var fs=new FileStream(handle,FileAccess.Write)){
    byte[] data=System.Text.Encoding.UTF8.GetBytes(body);
    fs.Write(data,0,data.Length);
   }
  }
 }
 [STAThread]
 public static void Main() {
  try { Run(); } catch(Exception e){Console.WriteLine("Failure: "+e.Message);Environment.Exit(1);}
 }
 static void Run() {
  Directory.CreateDirectory(Folder);
  var old=Drop("old.txt");
  File.SetCreationTimeUtc(old,DateTime.UtcNow.AddMinutes(-5));
  Drop("old2.mp3");
  using(var form=new Form()) {
   var handle=form.Handle;
   using(var r=new BrowserSongReceiver(form,Profile,Reply)){
    r.Start("hello%20world");Assert(Url=="https://www.xiagebao.com/s/hello%20world","url");
    File.Move(old,Path.Combine(Folder,"renamed.mp3"));
    Directory.CreateDirectory(Path.Combine(Folder,"sub")); Drop("sub/file.mp3");Drop("new.png");
    Delay(980);Assert(result==null&&prompt==0,"should ignore old, nested and unrelated");
    var temp=Drop("new.crdownload");var file=Path.Combine(Folder,"new.mp3");
    File.Move(temp,file);
    WaitFor("received");Assert(prompt==1,"single prompt");
    count++;
    Assert((string)result["name"]=="new"&&File.ReadAllText(Path.Combine(inbox,(string)result["token"]+".mp3"))==File.ReadAllText(file),"bad handoff");
    result=null;
    r.Start("");
    Assert(Url=="https://www.xiagebao.com/","empty");
    decision=DialogResult.No;
    Drop("rejected.mp3");
    WaitFor("rejected");
    Assert(prompt==2&&Directory.GetFiles(inbox).Length==count,"rejection");
    result=null;
    r.Start("https%3A%2F%2Fexample.org%2F");
    Assert(Url.StartsWith("https://www.xiagebao.com/s/"),"invalid origin");
    Drop("cancelled.mp3");
    r.Cancel();Delay(850);Assert(result==null&&prompt==2,"cancelled");
    r.Start("A");
    using(var fs=File.Create(Path.Combine(Folder,"big.mp3"))){fs.SetLength(32*1024*1024+1);}
    WaitFor("error");Assert(prompt==2,"large rejected");
    result=null;decision=DialogResult.Yes;
    r.Start("C");
    var changed=Drop("substitute.mp3");
    alter=()=>File.AppendAllText(changed,"altered");
    WaitFor("error");Assert(prompt==3&&Directory.GetFiles(inbox).Length==count,"changed file not copied");
    result=null;alter=null;
    r.Start("busy");
    using(var fs=File.Create(Path.Combine(Folder,"working.mp3"))){
     fs.WriteByte(80); Delay(880); Assert(result==null&&prompt==3,"locked file");
    }
    WaitFor("received");count++;
    result=null;
    // NTFS metadata is simulated in this isolated directory only.
    int before = prompt;
    r.Start("demo");
    string site = Drop("direct.mp3");
    Tag(site,
        "[ZoneTransfer]\r\nZoneId=3\r\nReferrerUrl=https://www.xiagebao.com/music/123\r\nHostUrl=https://cdn.example/123.mp3?secret=1\r\n");
    WaitFor("received");count++;
    Assert(prompt == before && (string)result["name"]=="direct","expected automatic receipt");
    Assert(!new JavaScriptSerializer().Serialize(result).Contains("secret"),"URL leak");
    result=null;
    r.Start("indirect");
    string foreign = Drop("foreign.mp3");
    Tag(foreign,
        "[ZoneTransfer]\r\nZoneId=3\r\nReferrerUrl=https://xiagebao.com.other.invalid/a\r\n");
    decision=DialogResult.No;
    WaitFor("rejected");
    Assert(prompt == before+1,"wrong site accepted");
    result=null;decision=DialogResult.Yes;
    Timeout=500;
    r.Start("T");
    WaitFor("timeout");Assert(Directory.GetFiles(inbox).Length==count,"no unsolicited copy");
    result=null;
    Timeout=180000;
    r.Start("T2");r.Dispose();Drop("late.mp3");Delay(900);Assert(result==null,"late unexpected reply");
   }
  }
  Console.WriteLine("PASS browser receiver");
 }
}
