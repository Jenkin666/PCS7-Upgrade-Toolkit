using System;
using System.Collections.Generic;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;
using System.Windows.Automation;
using A=System.Windows.Automation.AutomationElement;

internal class Bridge {
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h,StringBuilder b,int n);
    static string Text(IntPtr h) {
        var s=new StringBuilder(2048);GetWindowText(h,s,s.Capacity);return s.ToString();
    }
    static Condition Kind(ControlType t) {return new PropertyCondition(A.ControlTypeProperty,t);}
    static string Clean(string x) {return (x??"").Replace('\t',' ').Replace('\n',' ').Replace('\r',' ').Trim();}
    static IEnumerable<A> Find(A a,Condition c) {
        return a.FindAll(TreeScope.Descendants,c).Cast<A>();
    }
    static int[] Box(A a) {
        var r=a.Current.BoundingRectangle;
        if (r.IsEmpty) return new int[0];
        return new[]{(int)r.Left,(int)r.Top,(int)r.Right,(int)r.Bottom};
    }
    static string[] Tree(A root) {
        var path=new List<string>();
        var selected=Find(root,Kind(ControlType.TreeItem)).Where(a=>{
            object p;return a.TryGetCurrentPattern(SelectionItemPattern.Pattern,out p)&&((SelectionItemPattern)p).Current.IsSelected;
        }).ToArray();
        if(selected.Length!=1) return path.ToArray();
        A node=selected[0];
        while(node!=null && node.Current.ControlType==ControlType.TreeItem) {
            path.Insert(0,node.Current.Name);
            node=TreeWalker.ControlViewWalker.GetParent(node);
        }
        return path.ToArray();
    }
    static object Run(long handle,string command,string title,int index,string wanted,string expectedTree) {
        IntPtr hwnd=new IntPtr(handle);
        if (!IsWindowVisible(hwnd)||Text(hwnd)!=title) throw new Exception("窗口已改变，请重新读取。");
        A root=A.FromHandle(hwnd);
        if(command=="status") {
            var texts=new List<string>();
            foreach(A bar in Find(root,Kind(ControlType.StatusBar))){
                texts.Add(bar.Current.Name);
                texts.AddRange(Find(bar,Condition.TrueCondition).Select(x=>x.Current.Name));
            }
            return new {texts=texts};
        }
        if(command=="tree") {
            return new {nodes=Find(root,Kind(ControlType.TreeItem)).Select(n=>new {name=n.Current.Name,box=Box(n)}).ToArray()};
        }
        var manager=title.StartsWith("SIMATIC Manager",StringComparison.OrdinalIgnoreCase);
        string[] path=manager?Tree(root):new string[0];
        if(command=="locate" && (GetForegroundWindow()!=hwnd || (manager && String.Join("\\",path)!=expectedTree)))
            throw new Exception("清单焦点或 CPU 路径已改变。");
        var views=Find(root,new OrCondition(Kind(ControlType.List),Kind(ControlType.DataGrid),Kind(ControlType.Table))).ToList();
        if(views.Count==0) views.Add(root);
        if(command=="selected"){
            var results=new List<object>();
            foreach(A view in views){
                object pattern;
                A[] selected;
                if(view.TryGetCurrentPattern(SelectionPattern.Pattern,out pattern))
                    selected=((SelectionPattern)pattern).Current.GetSelection();
                else
                    selected=Find(view,new PropertyCondition(SelectionItemPattern.IsSelectedProperty,true)).ToArray();
                if(selected.Length==0) continue;
                var headers=Find(view,Kind(ControlType.HeaderItem)).Select(c=>Clean(c.Current.Name)).ToArray();
                foreach(A item in selected){
                    bool offscreen=item.Current.IsOffscreen;
                    var fields=item.FindAll(TreeScope.Children,Condition.TrueCondition).Cast<A>().Select(c=>c.Current.Name).ToList();
                    string label=item.Current.Name;
                    if(fields.Count+1==headers.Length && label.Length>0)fields.Insert(0,label);
                    results.Add(new {headers=headers,fields=fields,box=Box(item),offscreen=offscreen});
                }
            }
            return new {selected=results};
        }
        var lists=new List<object>();
        for(int i=0;i<views.Count;i++) {
            if(command=="locate" && i!=index) continue;
            var view=views[i];
            var head=Find(view,Kind(ControlType.HeaderItem)).Select(c=>Clean(c.Current.Name)).ToArray();
            var rows=new List<string>();
            var hits=new List<A>();
            int count=0;
            // Cache row and subitem names in one UIA request instead of a cross-process read per cell.
            { var cache=new CacheRequest();
                cache.Add(A.NameProperty);
                cache.TreeScope=TreeScope.Element|TreeScope.Children;
                AutomationElementCollection items;
                using(cache.Activate()) {
                    items=view.FindAll(TreeScope.Descendants,new OrCondition(Kind(ControlType.ListItem),Kind(ControlType.DataItem)));
                }
                count=items.Count;
                if(count>10000) throw new Exception("清单超过 10,000 行，请在工程工具内筛选。");
                foreach(A item in items) {
                    var fields=new List<string>();
                    if(item.CachedChildren!=null)
                        foreach(A c in item.CachedChildren) fields.Add(Clean(c.Cached.Name));
                    string name=Clean(item.Cached.Name);
                    if(fields.Count>0 && head.Length==fields.Count+1 && name.Length>0 && name!=fields[0]) fields.Insert(0,name);
                    string line=fields.Count>1?String.Join("\t",fields):name;
                    if(line.Trim().Length==0) continue;
                    if(command=="locate" && line==wanted) hits.Add(item);
                    rows.Add(line);
                }
            }
            if(command=="locate"){
                if(hits.Count!=1) throw new Exception("对象已改变或不唯一，请复核清单。");
                object scroll;
                A row=hits[0];
                if(row.TryGetCurrentPattern(ScrollItemPattern.Pattern,out scroll)) ((ScrollItemPattern)scroll).ScrollIntoView();
                if(row.Current.IsOffscreen || GetForegroundWindow()!=hwnd) throw new Exception("无法显示唯一的清单行。");
                var rect=Box(row);
                var parent=Box(view);
                if(rect.Length!=4 || parent.Length!=4) throw new Exception("无法确定列表可见范围。");
                int x=Math.Max(rect[0],parent[0])+12, y=(rect[1]+rect[3])/2;
                if(x>=Math.Min(rect[2],parent[2])||y<parent[1]||y>=parent[3]) throw new Exception("目标行不在可见范围内。");
                var node=A.FromPoint(new System.Windows.Point(x,y));
                for(int depth=0;node!=null&&depth<6;depth++,node=TreeWalker.RawViewWalker.GetParent(node))
                    if(Automation.Compare(row,node)) return new {point=new[]{x,y}};
                throw new Exception("目标行被遮挡，已取消双击。");
            }
            if(rows.Count>0) lists.Add(new {title=title,headers=head,rows=rows,count=count,index=i,tree=path});
        }
        if(command=="locate") throw new Exception("未找到对应清单。");
        return new {lists=lists};
    }
    [STAThread] static int Main(string[] args) {
        SetProcessDPIAware();
        Console.OutputEncoding=new UTF8Encoding(false);
        Console.InputEncoding=new UTF8Encoding(false);
        try {
            string title=Console.ReadLine(),line=Console.ReadLine(),tree=Console.ReadLine();
            object result=Run(long.Parse(args[0]),args[1],title,int.Parse(args[2]),line,tree);
            Console.Write(new JavaScriptSerializer {MaxJsonLength=33554432}.Serialize(result));
            return 0;
        } catch(Exception e){Console.Error.Write(e.Message);return 1;}
    }
}
