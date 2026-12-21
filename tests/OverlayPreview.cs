using System;
using System.Drawing;
using System.Reflection;
using System.Windows.Forms;
using System.Web.Script.Serialization;
class OverlayPreview {
    [STAThread] static void Main(){
        using(var form=new Frame()) {
            var method=typeof(Frame).GetMethod("UpdateState",BindingFlags.Instance|BindingFlags.NonPublic);
            var type=method.GetParameters()[0].ParameterType;
            var packet=new JavaScriptSerializer().Serialize(new {
                screen=new [] {-18000,-12000,-16080,-10800},showHud=true,showBorder=false,paused=false,
                lines=new [] {"01 块替换   运行中   8 / 36","P03G55FS062 · I105_2 / DI","拖动后已单击旧块 · 等待蓝色选中","Ctrl+Alt+F10 急停    用时 46s  余约 161s"}
            });
            method.Invoke(form,new object[] {new JavaScriptSerializer().Deserialize(packet,type)});
            using(var bitmap=new Bitmap(form.Width,form.Height)){
                form.DrawToBitmap(bitmap,form.ClientRectangle);
                bitmap.Save("build/overlay-preview.png",System.Drawing.Imaging.ImageFormat.Png);
            }
        }
    }
}
