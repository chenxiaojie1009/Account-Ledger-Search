// 台账查找后端升级内核：源程序不直接操作正在服务的 EXE；进程所有权和数据版本由控制器记账。
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;

namespace UpdateControl {
    internal static class ControlPlane {
        static readonly JavaScriptSerializer json=new JavaScriptSerializer{MaxJsonLength=1048576};
        static string root, work, ctl, stateFile, backendExe;
        static string[] caller;
        static int apiPort, listenerPort;
        static byte[] session;
        static readonly object processGate=new object();
        static readonly Dictionary<string,object> status=new Dictionary<string,object>{{"ok",true},{"phase","starting"}};
        static string Read(string p){try{return File.ReadAllText(p,Encoding.UTF8);}catch{return "";}}
        static Dictionary<string,object> Obj(string s){try{return json.Deserialize<Dictionary<string,object>>(s);}catch{return new Dictionary<string,object>();}}
        static string S(object v){return v==null?"":Convert.ToString(v);}
        static void Atomic(string p,string s){string t=p+".tmp-"+Guid.NewGuid().ToString("N");File.WriteAllText(t,s,Encoding.UTF8);if(File.Exists(p))File.Replace(t,p,null);else File.Move(t,p);}
        static string Hex(byte[] b){return BitConverter.ToString(b).Replace("-","").ToLowerInvariant();}
        static string Hash(string s){using(var h=SHA256.Create())return Hex(h.ComputeHash(Encoding.UTF8.GetBytes(s)));}
        static void Log(string s){try{File.AppendAllText(Path.Combine(work,"updater.log"),DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss.fff")+" "+s+"\r\n",Encoding.UTF8);}catch{}}
        static bool Eq(byte[] a,byte[] b){if(a==null||b==null||a.Length!=b.Length)return false;int acc=0;for(int i=0;i<a.Length;i++)acc|=a[i]^b[i];return acc==0;}
        static bool Exact(Stream s,byte[] b){int n=0;while(n<b.Length){int k=s.Read(b,n,b.Length-n);if(k<1)return false;n+=k;}return true;}
        static int FreePort(){var t=new TcpListener(IPAddress.Loopback,0);t.Start();int p=((IPEndPoint)t.LocalEndpoint).Port;t.Stop();return p;}
        static int Main(string[] args){
            root=Path.GetFullPath(Directory.GetCurrentDirectory());work=Path.Combine(root,"data","updates");ctl=Path.Combine(work,"control");stateFile=Path.Combine(work,"state.json");backendExe=Path.Combine(root,"TaizhangBackend.exe");
            Directory.CreateDirectory(ctl);Directory.CreateDirectory(Path.Combine(work,"releases"));
            try {
                if(args.Length>0 && args[0]=="--health-worker")return HealthWorker(args);
                string nonce=Environment.GetEnvironmentVariable("TZ_UPDATE_ONCE")??Guid.NewGuid().ToString("N");session=Encoding.UTF8.GetBytes(nonce);
                // Native control socket is authenticated with a per-instance key and only exposes fixed control messages.
                using(var mutex=new Mutex(false,"Local\\TaizhangControlledUpdater_"+Hash(root).Substring(0,16))){
                    if(!mutex.WaitOne(0))return 0;
                    try { return Serve(nonce); } finally { mutex.ReleaseMutex(); }
                }
            } catch(Exception ex) {Log(ex.ToString());return 1;}
        }
        static int Serve(string nonce){
            apiPort=FreePort();listenerPort=FreePort();var listener=new TcpListener(IPAddress.Loopback,listenerPort);listener.Start();
            status["servicePort"]=listenerPort;status["apiPort"]=apiPort;status["controllerPid"]=Process.GetCurrentProcess().Id;status["slot"]="stable";
            Atomic(Path.Combine(ctl,"listening.json"),json.Serialize(status));
            // Only the authenticated updater can talk to this listener, not the web app or LAN.
            Log("listening "+listenerPort+" for API "+apiPort);
            while(true) {using(var c=listener.AcceptTcpClient()){try{Handle(c);}catch(Exception e){Log(e.Message);}}}
        }
        static byte[] Mac(byte[] body){using(var h=new HMACSHA256(session))return h.ComputeHash(body);}
        static void Handle(TcpClient parent){
            parent.ReceiveTimeout=12000;parent.SendTimeout=12000;using(var stream=parent.GetStream()){
                byte[] header=new byte[4];if(!Exact(stream,header))return;int size=BitConverter.ToInt32(header,0);if(size<2||size>524288)return;
                byte[] data=new byte[size];if(!Exact(stream,data))return;using(var h=new HMACSHA256(session)){
                    byte[] supplied=new byte[32];using(var b=new MemoryStream(data,0,32))b.CopyTo(supplied,0);
                    if(!Eq(h.ComputeHash(data),supplied))return;
                    byte[] body=new byte[size-32];Buffer.BlockCopy(data,32,body,0,body.Length);
                    var response=new Dictionary<string,object>{{"ok",false},{"error","尚未启用换版"}};byte[] reply=Encoding.UTF8.GetBytes(json.Serialize(response));
                    byte[] len=BitConverter.GetBytes(reply.Length);stream.Write(len,0,4);stream.Write(reply,0,reply.Length);
                }
            }
        }
    }
}
