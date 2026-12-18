// 台账查找更新控制面：看门狗与升级事务共用临界区，不由网页指定进程或程序路径。
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Management.Automation;
using System.Net;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;

namespace UpdateControl {
  internal static class WatchWindow {
    // This handle is intentionally held by the upgrade thread during stop/start. The watchdog cannot open a new session.
    public static Mutex Take(string root){var m=new Mutex(false,"Local\\LedgerUpdateWindow-"+Tag(root));bool got=false;try{got=m.WaitOne(0);}catch(AbandonedMutexException){got=true;}if(!got){m.Dispose();throw new Exception("看门狗正在运行，请先停止旧监控");}return m;}
    static string Tag(string r){using(var h=SHA256.Create())return BitConverter.ToString(h.ComputeHash(Encoding.UTF8.GetBytes(r.ToLowerInvariant()))).Replace("-","").Substring(0,24);}
  }
  internal static class Daemon {
    static readonly JavaScriptSerializer J=new JavaScriptSerializer{MaxJsonLength=1048576};
    static string Root,Work,Stage,Runtime,State,Exe;
    static int ApiPort,ControlPort;
    static byte[] Key;
    static Process Api;
    static readonly object ApiGate=new object();
    static Dictionary<string,object> Phase=new Dictionary<string,object>{{"state","idle"},{"message","就绪"}};
    static void Log(string s){try{Directory.CreateDirectory(Work);File.AppendAllText(Path.Combine(Work,"daemon.log"),DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss.fff")+" "+s+"\r\n",Encoding.UTF8);}catch{}}
    static string Read(string p){try{return File.ReadAllText(p,Encoding.UTF8);}catch{return "";}}
    static void Atom(string p,string t){string v=p+".tmp-"+Guid.NewGuid().ToString("N");File.WriteAllText(v,t,Encoding.UTF8);if(File.Exists(p))File.Replace(v,p,null);else File.Move(v,p);}
    static Dictionary<string,object> Obj(string t){try{return J.Deserialize<Dictionary<string,object>>(t);}catch{return new Dictionary<string,object>();}}
    static string S(Dictionary<string,object> d,string k){object v;return d.TryGetValue(k,out v)&&v!=null?Convert.ToString(v):"";}
    static bool Eq(byte[] a,byte[] b){if(a==null||b==null||a.Length!=b.Length)return false;int n=0;for(int i=0;i<a.Length;i++)n|=a[i]^b[i];return n==0;}
    static string Hex(byte[] b){return BitConverter.ToString(b).Replace("-","").ToLowerInvariant();}
    static int Main(string[] args){
      Root=Path.GetFullPath(Directory.GetCurrentDirectory());Work=Path.Combine(Root,"data","updates");Stage=Path.Combine(Work,"staging");Runtime=Path.Combine(Work,"runtime");State=Path.Combine(Work,"state.json");Exe=Path.Combine(Work,"bin","TaizhangBackend.exe");
      Directory.CreateDirectory(Stage);Directory.CreateDirectory(Runtime);Directory.CreateDirectory(Path.GetDirectoryName(Exe));
      try{
        if(args.Length>0&&args[0]=="--help"){Console.WriteLine("台账更新入口");return 0;}
        Key=new byte[32];using(var r=RNGCryptoServiceProvider.Create())r.GetBytes(Key);
        ApiPort=int.Parse(Environment.GetEnvironmentVariable("TZ_API_PORT")??"10600");
        var c=new TcpListener(IPAddress.Loopback,0);c.Start();ControlPort=((IPEndPoint)c.LocalEndpoint).Port;
        using(var registry=new Mutex(false,"Local\\TaizhangDaemon-"+Hex(Key).Substring(0,24))){if(!registry.WaitOne(0))return 0;try{
          var window=WatchWindow.Take(Root);
          try{
            if(!File.Exists(State))Atom(State,J.Serialize(new Dictionary<string,object>{{"version","5.1.0"},{"status","idle"}}));
            WriteServiceInfo();
            while(true)using(var client=c.AcceptTcpClient()){try{Handle(client);}catch(Exception e){Log(e.Message);}};
          }finally{window.ReleaseMutex();}
        }finally{registry.ReleaseMutex();}}
      }catch(Exception e){Log(e.ToString());return 1;}
    }
    static void WriteServiceInfo(){Atom(Path.Combine(Work,"service.json"),J.Serialize(new Dictionary<string,object>{{"port",ControlPort},{"apiPort",ApiPort},{"pid",Process.GetCurrentProcess().Id},{"key",Hex(Key)}}));}
    static Process ApiProcess(){return null;}
    static void Handle(TcpClient client){
      client.ReceiveTimeout=12000;client.SendTimeout=12000;using(var s=client.GetStream()){
        byte[] header=new byte[4];if(!Exact(s,header))return;int size=BitConverter.ToInt32(header,0);if(size<2||size>2097152)return;
        byte[] data=new byte[size];if(!Exact(s,data))return;byte[] signature=new byte[32];if(!Exact(s,signature))return;
        using(var h=new HMACSHA256(Key)){if(!Eq(h.ComputeHash(data),signature))return;}
        byte[] reply=Encoding.UTF8.GetBytes(J.Serialize(Respond(Obj(Encoding.UTF8.GetString(data)))));byte[] len=BitConverter.GetBytes(reply.Length);s.Write(len,0,4);s.Write(reply,0,reply.Length);
      }
    }
    static bool Exact(Stream s,byte[] b){int p=0;while(p<b.Length){int n=s.Read(b,p,b.Length-p);if(n<1)return false;p+=n;}return true;}
    static Dictionary<string,object> Respond(Dictionary<string,object> req){
      if(S(req,"action")=="status")return new Dictionary<string,object>{{"ok",true},{"canUpdate",false},{"live",true},{"phase",Phase},{"version",S(Obj(Read(State)),"version")}};
      return new Dictionary<string,object>{{"ok",false},{"error","尚未启用：当前进程不在更新管理事务中"}};
    }
  }
}
