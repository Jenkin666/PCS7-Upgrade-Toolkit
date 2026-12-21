using System;
using System.Drawing;
using System.Windows.Forms;
using System.Runtime.InteropServices;
using System.Threading;
using System.Text;
using System.Web.Script.Serialization;

class Hint : Form {
    [DllImport("user32.dll")] static extern bool SetWindowDisplayAffinity(IntPtr hwnd,uint flags);
    [DllImport("user32.dll")] static extern bool GetWindowDisplayAffinity(IntPtr hwnd,out uint flags);
    [DllImport("user32.dll",SetLastError=true)] static extern bool SetWindowPos(IntPtr hwnd,IntPtr after,int x,int y,int w,int h,uint flags);
    [StructLayout(LayoutKind.Sequential)] struct Rect {public int left,top,right,bottom;}
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr hwnd,out Rect rect);
    public bool Excluded {get;private set;}
    public int[] LocationOnScreen() {
        Rect rc;
        if(!Visible || !GetWindowRect(Handle,out rc))return null;
        return new[]{rc.left,rc.top,rc.right,rc.bottom};
    }
    public void Place(Rectangle bounds,bool promote) {
        if(!Visible) {
            Bounds=bounds;
            Show();
            promote=true;
            uint flags;
            Excluded=SetWindowDisplayAffinity(Handle,0x11) && GetWindowDisplayAffinity(Handle,out flags) && flags==0x11;
        }
        var r=LocationOnScreen();
        if(promote || r==null || r[0]!=bounds.Left || r[1]!=bounds.Top || r[2]!=bounds.Right || r[3]!=bounds.Bottom || !TopMost) {
            if(!SetWindowPos(Handle,new IntPtr(-1),bounds.Left,bounds.Top,bounds.Width,bounds.Height,0x0010|0x0040))
                throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
        }
    }
    protected override bool ShowWithoutActivation {get {return true;}}
    protected override CreateParams CreateParams {
        get { var p=base.CreateParams;p.ExStyle|=0x080800A0; return p; }
    }
    public Hint(){
        FormBorderStyle=FormBorderStyle.None;ShowInTaskbar=false;TopMost=true;
        Opacity=0.97;StartPosition=FormStartPosition.Manual;AutoScaleMode=AutoScaleMode.None;
        BackColor=Color.FromArgb(13,39,51); DoubleBuffered=true;
    }
    protected override void WndProc(ref Message m) {
        if (m.Msg==0x84) { m.Result=new IntPtr(-1);return; }
        base.WndProc(ref m);
    }
}
class Frame : Hint {
    class State {
        public int[] screen {get;set;}
        public int[] anchor {get;set;}
        public string[] lines {get;set;}
        public bool paused {get;set;}
        public int? transparency {get;set;}
        public string position {get;set;}
        public int offsetX {get;set;}
        public int offsetY {get;set;}
        public bool showHud {get;set;}
        public bool showBorder {get;set;}
    }
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr context);
    [DllImport("user32.dll",SetLastError=true)]
    static extern bool SetLayeredWindowAttributes(IntPtr hwnd,uint key,byte alpha,uint flags);
    byte hudAlpha=128;
    readonly Hint[] edges={new Hint(),new Hint(),new Hint(),new Hint()};
    readonly Font title=new Font("Microsoft YaHei UI",13,FontStyle.Bold,GraphicsUnit.Pixel);
    readonly Font detail=new Font("Microsoft YaHei UI",12,FontStyle.Regular,GraphicsUnit.Pixel);
    State state;
    Rectangle hudBounds;
    public Frame() {
        BackColor=Color.FromArgb(239,248,250);
        Opacity=.50;
    }
    void UpdateState(State s) {
        bool promote=state==null || state.paused!=s.paused;
        state=s;
        if(s.showHud){
            if(hudBounds.IsEmpty) {
                var a=s.anchor??s.screen;
                int width=Math.Min(288,a[2]-a[0]-20);
                int height=94;
                string pos=s.position??"BC";
                int x=pos[1]=='L'?a[0]+10:pos[1]=='R'?a[2]-width-10:a[0]+(a[2]-a[0]-width)/2;
                int y=pos[0]=='T'?a[1]+10:pos[0]=='B'?a[3]-height-10:a[1]+(a[3]-a[1]-height)/2;
                x=Math.Max(a[0],Math.Min(a[2]-width,x+s.offsetX));
                y=Math.Max(a[1],Math.Min(a[3]-height,y+s.offsetY));
                hudAlpha=(byte)Math.Round(255.0*(100-Math.Max(0,Math.Min(95,s.transparency??50)))/100);
                hudBounds=new Rectangle(x,y,width,height);
            }
            bool first=!Visible;
            Place(hudBounds,promote);
            if(first) {
                // WinForms skips the alpha update when Opacity returns to
                // 1.0. Keep the click-through layered style also at 0% transparency.
                if(!SetLayeredWindowAttributes(Handle,0,hudAlpha,2))
                    throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
            }
            Invalidate();
        } else Hide();
        if(s.showBorder) {
            var b=s.screen;
            Rectangle area=Rectangle.FromLTRB(b[0],b[1],b[2],b[3]);
            var color=s.paused?Color.FromArgb(221,147,41):Color.FromArgb(14,176,163);
            foreach(var edge in edges)if(edge.BackColor!=color)edge.BackColor=color;
            edges[0].Place(new Rectangle(area.Left,area.Top,area.Width,3),promote);
            edges[1].Place(new Rectangle(area.Left,area.Bottom-3,area.Width,3),promote);
            edges[2].Place(new Rectangle(area.Left,area.Top,3,area.Height),promote);
            edges[3].Place(new Rectangle(area.Right-3,area.Top,3,area.Height),promote);
        } else foreach(var edge in edges)edge.Hide();
    }
    string DisplayState(JavaScriptSerializer json) {
        var hud=LocationOnScreen();
        var bars=Array.ConvertAll(edges,e=>e.LocationOnScreen());
        bool exclude=(!Visible||Excluded) && Array.TrueForAll(edges,e=>!e.Visible||e.Excluded);
        return json.Serialize(new {hud=hud,bars=bars,excluded=exclude,workArea=state.anchor,monitor=state.screen});
    }
    protected override void OnPaint(PaintEventArgs e){
        if(state==null)return;
        var accent=state.paused?Color.FromArgb(162,81,8):Color.FromArgb(0,97,99);
        using(var brush=new SolidBrush(accent))e.Graphics.FillRectangle(brush,0,0,4,Height);
        using(var pen=new Pen(Color.FromArgb(127,174,183)))e.Graphics.DrawRectangle(pen,0,0,Width-1,Height-1);
        for(int i=0;i<Math.Min(state.lines.Length,4);i++)
            TextRenderer.DrawText(e.Graphics,state.lines[i],i==0?title:detail,
                new Rectangle(11,4+21*i,Width-18,21),
                i==0?accent:i==3?Color.FromArgb(56,83,95):Color.FromArgb(15,42,58),
                TextFormatFlags.VerticalCenter|TextFormatFlags.EndEllipsis|TextFormatFlags.SingleLine|TextFormatFlags.NoPrefix);
    }
    [STAThread] static void Main(){
        try {
            if(!SetProcessDpiAwarenessContext(new IntPtr(-4)))SetProcessDPIAware();
        } catch(EntryPointNotFoundException){SetProcessDPIAware();}
        Console.InputEncoding=new UTF8Encoding(false);
        var f=new Frame(); IntPtr handle=f.Handle;
        var reader=new Thread(()=>{
            var json=new JavaScriptSerializer();
            try {
                string line;
                while((line=Console.ReadLine())!=null) {
                    var s=json.Deserialize<State>(line);
                    string ack=(string)f.Invoke((Func<string>)(()=>{
                        f.UpdateState(s);
                        return f.DisplayState(json);
                    }));
                    Console.WriteLine(ack);
                }
            } finally {f.BeginInvoke((Action)(()=>Application.ExitThread()));}
        });
        reader.IsBackground=true;reader.Start();
        Application.Run();
    }
}
