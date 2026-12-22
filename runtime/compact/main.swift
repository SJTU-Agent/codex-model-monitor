import AppKit
import ApplicationServices
func attr(_ el: AXUIElement,_ k:String)->CFTypeRef? {
    var v:CFTypeRef?
    guard AXUIElementCopyAttributeValue(el,k as CFString,&v) == .success else {return nil}
    return v
}
func str(_ e:AXUIElement,_ k:String)->String{attr(e,k) as? String ?? ""}
func frame(_ e:AXUIElement)->CGRect? {
    guard let x=attr(e,"AXPosition"), let y=attr(e,"AXSize"),CFGetTypeID(x)==AXValueGetTypeID(),CFGetTypeID(y)==AXValueGetTypeID() else {return nil}
    var p=CGPoint.zero;var s=CGSize.zero
    guard AXValueGetValue(x as! AXValue,.cgPoint,&p),AXValueGetValue(y as! AXValue,.cgSize,&s) else{return nil}
    return CGRect(origin:p,size:s)
}
func children(_ el:AXUIElement)->[AXUIElement] {attr(el,"AXChildren") as? [AXUIElement] ?? []}
// Only inspect app/window identity and control geometry. Never read message or input values.
struct Placement {
    let title:String
    let window:CGRect
    let box:CGRect
    let editor:AXUIElement
}
final class Geometry {
    var old:Placement?
    var window:AXUIElement?
    var visited=0
    func form(_ f:CGRect,_ w:CGRect,_ lineage:[CGRect])->CGRect? {
        if f.width<125 || f.maxY<w.maxY-172 || f.minY<w.minY+94 {return nil}
        return lineage.reversed().first { x in
            let gap=x.width-f.width, top=f.minY-x.minY, bottom=x.maxY-f.maxY
            guard top>=0,bottom>=0,x.contains(f),x.height<w.height*0.83,
                w.insetBy(dx:-1,dy:-1).contains(x) else{return false}
            let multiline=gap>=5 && gap<=124 && top<112 && bottom>=28 && bottom<145
            let single=gap>=72 && gap<=430 && top<=22 && bottom<=22 && x.width>=250 &&
                       x.height>=38 && x.height<=180 && f.minX-x.minX>=20 && x.maxX-f.maxX>=40
            return multiline || single
        }
    }
    func walk(_ e:AXUIElement,_ w:CGRect,_ parents:[CGRect],_ depth:Int)->(AXUIElement,CGRect)? {
        if visited>=145 || depth>45{return nil}
        visited+=1
        let role=str(e,"AXRole")
        if !["AXWindow","AXGroup","AXWebArea","AXScrollArea","AXSplitGroup","AXTextArea","AXLayoutArea","AXGenericElement","AXSection"].contains(role){return nil}
        guard let f=frame(e),f.width>=120,f.height>12,f.intersects(w),f.maxY>=w.maxY-172 else{return nil}
        if role=="AXTextArea" {
            if let area=form(f,w,parents) {return (e,area)}
            return nil
        }
        if role=="AXWebArea" && depth>14 {return nil}
        let items=children(e)
        // The conversation column precedes any right preview. Its editor is at the bottom.
        if items.count>28{return nil}
        let next=parents+[f]
        let order=depth>19 ? Array(items.reversed()) : items
        for child in order {
            if let res=walk(child,w,next,depth+1){return res}
        }
        return nil
    }
    func current(_ pid:pid_t,renew:Bool)->Placement? {
        let app=AXUIElementCreateApplication(pid)
        AXUIElementSetMessagingTimeout(app,0.12)
        guard let v=attr(app,"AXFocusedWindow") ?? attr(app,"AXMainWindow") else{return nil}
        let win=v as! AXUIElement
        let title=str(win,"AXTitle")
        guard !title.isEmpty,title.count<=200,let w=frame(win),w.height>=315,w.width>=310,
              (attr(win,"AXMinimized") as? Bool) != true,
              str(win,"AXSubrole") != "AXDialog", (attr(win,"AXSheets") as? [AXUIElement] ?? []).isEmpty else{return nil}
        if let old=old,let prev=window,CFEqual(prev,win),title==old.title,old.window==w,!renew,let f=frame(old.editor) {
            var chain:[CGRect]=[]
            var e=old.editor
            for _ in 0..<7 {
                guard let p=attr(e,"AXParent") else{break}
                e=p as! AXUIElement
                if let rect=frame(e){chain.insert(rect,at:0)}
                if let box=form(f,w,chain) {
                    let place=Placement(title:title,window:w,box:box,editor:old.editor)
                    self.old=place;return place
                }
            }
        }
        visited=0
        guard let (editor,box)=walk(win,w,[],0) else{old=nil;return nil}
        let place=Placement(title:title,window:w,box:box,editor:editor)
        window=win;old=place;return place
    }
}

struct Branch:Codable,Equatable {
    var source:String, name:String, status:String, level:String, branch:String
    var depth:Int
}
struct Badge:Codable,Equatable {
    let source:String
    let name:String
    let status:String
    let level:String
    let children:Int
    var branches:[Branch]?=nil
    var title:String?=nil
}
let folder=URL(fileURLWithPath:CommandLine.arguments[0]).standardizedFileURL.deletingLastPathComponent()
class Backend {
    var proc:Process?
    var input=Pipe(),output=Pipe()
    var stamp:Double=0
    var current=""
    var last:Badge?
    func stop() {
        try? input.fileHandleForWriting.close()
        if let p=proc,p.isRunning {p.terminate()}
        proc=nil;current="";last=nil
    }
    func read(_ title:String)->Badge? {
        let now=ProcessInfo.processInfo.systemUptime
        if title==current,now-stamp<0.62{return last}
        stamp=now;current=title;last=nil
        do{
            if proc?.isRunning != true {
                let p=Process();input=Pipe();output=Pipe()
                p.executableURL=URL(fileURLWithPath:(FileManager.default.isExecutableFile(atPath: folder.deletingLastPathComponent().appendingPathComponent("python/bin/python3").path) ? folder.deletingLastPathComponent().appendingPathComponent("python/bin/python3").path : "/opt/homebrew/bin/python3"))
                p.arguments=["-I","-B","-S",folder.appendingPathComponent("mini.py").path]
                p.standardInput=input;p.standardOutput=output;p.standardError=FileHandle.nullDevice
                p.environment=["HOME":NSHomeDirectory(),"PATH":"/usr/bin:/bin:/opt/homebrew/bin"]
                try p.run();proc=p
            }
            var data=try JSONEncoder().encode(title);data.append(10)
            try input.fileHandleForWriting.write(contentsOf:data)
            var wait=pollfd(fd:output.fileHandleForReading.fileDescriptor,events:Int16(POLLIN),revents:0)
            guard poll(&wait,1,980)>0 else {stop();return nil}
            let result=output.fileHandleForReading.availableData
            if result.isEmpty {stop();return nil}
            last=try JSONDecoder().decode(Badge?.self,from:result)
            return last
        }catch{stop();return nil}
    }
}
func clamp(_ value:CGFloat,_ a:CGFloat,_ b:CGFloat)->CGFloat{return min(b,max(a,value))}
final class Pill:NSView {
    var badge=Badge(source:"",name:"",status:"",level:"unknown",children:0)
    override var isOpaque:Bool { false }
    var sourceFont:NSFont{.systemFont(ofSize:10,weight:.regular)}
    var modelFont:NSFont{.systemFont(ofSize:11,weight:.medium)}
    var statusFont:NSFont{.systemFont(ofSize:10,weight:.medium)}
    var branchFont:NSFont{.systemFont(ofSize:10.5,weight:.medium)}
    var rows:[Branch]{Array((badge.branches ?? []).prefix(5))}
    var extra:Int {max(0,badge.children-rows.count)}
    var preferredHeight:CGFloat { 24+CGFloat(rows.count)*20+(extra>0 ? 17:0)+(rows.isEmpty ? 0:4) }
    func measure(_ s:String,_ font:NSFont)->CGFloat{ceil((s as NSString).size(withAttributes:[.font:font]).width)}
    var preferred:CGFloat {
        let line=measure(badge.source,sourceFont)+measure(badge.name,modelFont)+measure(badge.status,statusFont)+51
        return max(158,ceil(line),rows.isEmpty ? 0:324)
    }
    override func draw(_ dirtyRect:NSRect){
        let dark=effectiveAppearance.bestMatch(from:[.darkAqua,.aqua]) == .darkAqua
        let shape=NSBezierPath(roundedRect:bounds.insetBy(dx:0.5,dy:0.5),xRadius:11.5,yRadius:11.5)
        let bg=dark ? NSColor(white:0.148,alpha:0.99):NSColor(white:0.993,alpha:0.99)
        let ink=dark ? NSColor(white:0.945,alpha:1):NSColor(white:0.133,alpha:1)
        let dim=dark ? NSColor(white:0.755,alpha:1):NSColor(white:0.37,alpha:1)
        let line=dark ? NSColor(white:0.28,alpha:1):NSColor(white:0.87,alpha:1)
        func color(_ level:String)->NSColor{
            switch level {
            case "down":return dark ? NSColor(red:1,green:0.55,blue:0.52,alpha:1):NSColor(red:0.74,green:0.135,blue:0.12,alpha:1)
            case "warn":return dark ? .systemOrange:NSColor(red:0.65,green:0.32,blue:0.01,alpha:1)
            case "match":return dark ? .systemMint:NSColor(red:0,green:0.425,blue:0.37,alpha:1)
            default:return dim
            }
        }
        bg.setFill();shape.fill();line.setStroke();shape.lineWidth=0.75;shape.stroke()
        let width=bounds.width
        func text(_ s:String,_ x:CGFloat,_ y:CGFloat,_ w:CGFloat,_ font:NSFont,_ color:NSColor,
                  _ mode:NSLineBreakMode = .byTruncatingTail) {
            if w<3{return}
            let p=NSMutableParagraphStyle();p.lineBreakMode=mode
            let h=ceil(font.ascender-font.descender+font.leading)
            let rect=NSRect(x:x,y:round(y-h/2),width:w,height:h+1)
            (s as NSString).draw(in:rect,withAttributes:[.font:font,.foregroundColor:color,.paragraphStyle:p])
        }
        func lane(_ x:CGFloat,_ y:CGFloat,_ source:String,_ name:String,_ state:String,_ level:String,_ branch:Bool){
            let tone=color(level)
            let mainFont=branch ? branchFont:modelFont
            let abbreviated:[String:String]=["模型变化 · 降级未知":"模型变化","同名 · 降级未知":"名称一致","型号不同 · 降级未知":"型号不同","行为异常 · 降级未知":"行为异常","请求有变 · 未回报":"请求有变"]
            let cap=max(35,(width-x)*0.47)
            let state=measure(state,statusFont)>cap ? (abbreviated[state] ?? state):state
            let sw=min(measure(state,statusFont),cap)
            let divider=width-sw-28
            let roleWidth=measure(source,sourceFont)
            let canShow=divider-x>roleWidth+49
            if canShow { text(source,x,y,roleWidth+2,sourceFont,level=="down" ? tone:dim) }
            let left=canShow ? x+roleWidth+5:x
            text(name,left,y,divider-left-5,mainFont,level=="down" ? tone:ink,.byTruncatingMiddle)
            if !branch { line.setFill();NSRect(x:divider,y:y-6,width:1,height:12).fill() }
            tone.setFill()
            let dot=NSBezierPath(ovalIn:NSRect(x:divider+8,y:y-2.5,width:5,height:5))
            if level=="unknown"{tone.setStroke();dot.lineWidth=1;dot.stroke()}else{dot.fill()}
            text(state,divider+18,y,sw+2,statusFont,tone)
        }
        let top=bounds.height-12
        let heading=(badge.title ?? "")
        let offset:CGFloat = !rows.isEmpty && !heading.isEmpty && width>=278 ? 96:10
        if offset>10 {text(heading,10,top,79,modelFont,ink)}
        lane(offset,top,badge.source,badge.name,badge.status,badge.level,false)
        if !rows.isEmpty{
            line.setFill();NSRect(x:11,y:top-12,width:width-22,height:0.75).fill()
        }
        for (i,r) in rows.enumerated(){
            let y=top-CGFloat(i)*20-23
            let indent=CGFloat(min(2,max(0,r.depth-1)))*7
            let joint=NSBezierPath();line.setStroke();joint.lineWidth=1
            joint.move(to:CGPoint(x:14,y:y+10))
            joint.line(to:CGPoint(x:14,y:y+3))
            joint.curve(to:CGPoint(x:17,y:y),controlPoint1:CGPoint(x:14,y:y+1),controlPoint2:CGPoint(x:15,y:y))
            joint.line(to:CGPoint(x:21+indent,y:y))
            if i<rows.count-1{joint.move(to:CGPoint(x:14,y:y+3));joint.line(to:CGPoint(x:14,y:y-10))}
            joint.stroke()
            let col:CGFloat=width>=278 ? 96:width>=215 ? 69:53
            text(r.branch,25+indent,y,col-29-indent,branchFont,ink)
            lane(col,y,r.source,r.name,r.status,r.level,true)
        }
        if extra>0 {text("另有 \(extra) 个子代理，详见模型监控",24,11,width-30,sourceFont,dim)}
    }
}
func placement(_ match:Placement,_ wanted:CGFloat,_ height:CGFloat)->CGRect? {
    let b=match.box
    // Leave the bottom centre scroll button and the input entirely uncovered.
    let maxWidth=floor(b.width/2)-29
    let width=min(wanted,maxWidth,362)
    guard width>=150 else{return nil}
    let r=CGRect(x:floor(b.maxX-width-1),y:floor(b.minY-5-height),width:width,height:height)
    guard match.window.insetBy(dx:2,dy:2).contains(r),!r.intersects(b) else{return nil}
    return r
}
final class Glass:NSPanel {
    override var canBecomeKey:Bool {false}
    override var canBecomeMain:Bool {false}
}
let bundle="com.openai.codex"
func host()->NSRunningApplication?{
    let apps=NSRunningApplication.runningApplications(withBundleIdentifier:bundle)
    return apps.first(where:{$0.isActive}) ?? apps.first
}
func foreground(_ pid:pid_t)->Bool {
    let app=NSWorkspace.shared.frontmostApplication
    return app?.bundleIdentifier==bundle && app?.processIdentifier==pid
}
let workspace=NSWorkspace.shared
let app=NSApplication.shared
app.setActivationPolicy(.accessory)
signal(SIGPIPE,SIG_IGN)
let geometry=Geometry(),backend=Backend()
let pill=Pill(frame:NSRect(x:0,y:0,width:206,height:24))
func renderSamples(_ size:NSSize,_ prefix:String) throws {
    pill.setFrameSize(size)
    for (name,mode) in [("light",NSAppearance.Name.aqua),("dark",NSAppearance.Name.darkAqua)] {
        pill.appearance=NSAppearance(named:mode)
        let pixel=NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:Int(size.width)*3,pixelsHigh:Int(size.height)*3,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
        pixel.size=size
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current=NSGraphicsContext(bitmapImageRep:pixel)
        pill.draw(pill.bounds);NSGraphicsContext.restoreGraphicsState()
        try pixel.representation(using:.png,properties:[:])!.write(to:URL(fileURLWithPath:prefix+"-"+name+".png"))
    }
}
if CommandLine.arguments.contains("--pipe-sample"){
    defer{backend.stop()}
    guard let title=readLine(),!title.isEmpty,let value=backend.read(title) else{print("no exact match");exit(4)}
    pill.badge=value
    try renderSamples(NSSize(width:pill.preferred,height:pill.preferredHeight),"current")
    print("matched",value.name,value.status,"children",value.children)
    backend.stop()
    exit(0)
}
if CommandLine.arguments.contains("--sample"){
    let rows=[
        Branch(source:"回报",name:"Model A",status:"名称一致",level:"match",branch:"文献检索",depth:1),
        Branch(source:"降智到",name:"Model B",status:"回报",level:"down",branch:"代码审查",depth:1),
        Branch(source:"回报",name:"Model A",status:"模型变化 · 降级未知",level:"warn",branch:"对照分析",depth:1)]
    pill.badge=Badge(source:"请求",name:"Model A",status:"未回报",level:"unknown",children:3,branches:rows,title:"示例对话")
    try renderSamples(NSSize(width:pill.preferred,height:pill.preferredHeight),"tree")
    try renderSamples(NSSize(width:215,height:pill.preferredHeight),"tree-narrow")
    let w=CGRect(x:0,y:33,width:1470,height:923)
    let t=CGRect(x:381,y:889,width:471,height:44)
    let v=CGRect(x:332,y:884,width:759,height:53)
    precondition(geometry.form(t,w,[w,v])==v)
    precondition(geometry.form(CGRect(x:350,y:845,width:720,height:40),w,[w,CGRect(x:332,y:835,width:759,height:102)]) != nil)
    precondition(geometry.form(CGRect(x:350,y:300,width:640,height:44),w,[w])==nil)
    print("layout fixtures passed")
    exit(0)
}
if CommandLine.arguments.contains("--probe") || CommandLine.arguments.contains("--preview"){
    defer{backend.stop()}
    guard AXIsProcessTrusted() else{print("no existing accessibility access");exit(2)}
    guard let pid=host()?.processIdentifier, let match=geometry.current(pid,renew:true) else {print("no composer",geometry.visited);exit(3)}
    guard let b=backend.read(match.title) else {print("title has no unique data");exit(4)}
    pill.badge=b
    guard let pos=placement(match,pill.preferred,pill.preferredHeight) else {print("no space");exit(5)}
    print("matched",b.source,b.name,b.status,"editor",match.box,"tag",pos,"visited",geometry.visited,"foreground",foreground(pid))
    if CommandLine.arguments.contains("--preview"){
        try renderSamples(pos.size,"label")
    }
    backend.stop();exit(0)
}
private let statusURL=folder.appendingPathComponent("health")
private let singleton=open(folder.appendingPathComponent("lock").path,O_CREAT|O_RDWR,0o600)
guard singleton>=0,flock(singleton,LOCK_EX|LOCK_NB)==0 else {exit(0)}
var prior=""
func status(_ text:String){
    if prior==text{return}
    prior=text
    let log="\(getpid()) \(text) \(Int(Date().timeIntervalSince1970))\n"
    try? log.write(to:statusURL,atomically:true,encoding:.utf8)
}
guard AXIsProcessTrusted() else {status("access-unavailable");exit(2)}
guard let owner=host() else{status("no-host");exit(3)}
let pid=owner.processIdentifier
let glass=Glass(contentRect:pill.bounds,styleMask:[.nonactivatingPanel,.borderless],backing:.buffered,defer:false)
glass.backgroundColor = .clear
glass.isOpaque=false
glass.hasShadow=false
glass.ignoresMouseEvents=true
glass.isMovable=false
glass.isReleasedWhenClosed=false
glass.hidesOnDeactivate=false
glass.isFloatingPanel=true
glass.level = .floating
glass.collectionBehavior=[.canJoinAllSpaces,.fullScreenAuxiliary,.ignoresCycle,.transient]
glass.animationBehavior = .none
glass.contentView=pill
glass.setAccessibilityElement(false)
let worker=DispatchQueue(label:"local.modelguard.badge",qos:.utility)
var busy=false,generation=0,scan=0
var lastSample:TimeInterval=0
var lastFocus:TimeInterval=0
var idle=true
let clock={ProcessInfo.processInfo.systemUptime}
let hide: @MainActor (String) -> Void = { reason in
    if glass.isVisible {glass.orderOut(nil)}
    status(reason)
}
@MainActor func invalidate(_ reason:String){
    generation+=1;scan=0;hide(reason)
}
let end: @MainActor () -> Void = {
    hide("stopped")
    app.terminate(nil)
}
@MainActor func draw(_ loc:Placement,_ value:Badge){
    guard foreground(pid),owner.isActive,!owner.isHidden,let primary=NSScreen.screens.first else{hide("background");return}
    pill.badge=value
    guard let measured=placement(loc,pill.preferred,pill.preferredHeight) else{hide("no-space");return}
    let r=CGRect(x:measured.minX,y:primary.frame.maxY-measured.maxY,width:measured.width,height:measured.height)
    guard NSScreen.screens.contains(where:{$0.frame.contains(r)}) else {hide("off-screen");return}
    if r.insetBy(dx:-4,dy:-3).contains(NSEvent.mouseLocation) {hide("pointer");return}
    if glass.frame != r {glass.setFrame(r,display:false);pill.frame=NSRect(origin:.zero,size:r.size)}
    pill.needsDisplay=true
    if !glass.isVisible {glass.orderFrontRegardless()}
    status(glass.isVisible ? "shown-"+value.level : "hidden")
}
@MainActor func refresh(){
    if owner.isTerminated {end();return}
    let now=clock()
    if !foreground(pid) || !owner.isActive || owner.isHidden {
        if prior != "background" {invalidate("background")}
        if !busy && !idle && now-lastFocus>25 {idle=true;worker.async {backend.stop();geometry.old=nil;geometry.window=nil}}
        return
    }
    lastFocus=now
    if glass.isVisible && now-lastSample>1.45 {hide("waiting")}
    if busy {return}
    let epoch=generation
    let force=scan%15==0
    scan+=1;busy=true;idle=false
    worker.async{
        let loc=geometry.current(pid,renew:force)
        let value=loc.flatMap {backend.read($0.title)}
        let valid=loc.map { match in geometry.window.map{ win in str(win,"AXTitle")==match.title && frame(win)==match.window } ?? false } ?? false
        let badge=valid ? value : nil
        DispatchQueue.main.async{
            busy=false
            guard epoch==generation,foreground(pid) else{return}
            lastSample=clock()
            guard let match=loc else {hide("no-composer");return}
            guard let badge=badge else {hide("no-unique-match");return}
            draw(match,badge)
        }
    }
}
var observers:[NSObjectProtocol]=[]
for name in [NSWorkspace.didActivateApplicationNotification,NSWorkspace.activeSpaceDidChangeNotification,NSWorkspace.willSleepNotification,NSWorkspace.didHideApplicationNotification] {
    observers.append(workspace.notificationCenter.addObserver(forName:name,object:nil,queue:.main){_ in
        DispatchQueue.main.async {invalidate("changing");refresh()}
    })
}
let every=Timer(timeInterval:0.38,repeats:true){_ in DispatchQueue.main.async {refresh()}}
every.tolerance=0.06
RunLoop.main.add(every,forMode:.common)
var signals:[DispatchSourceSignal]=[]
for sig in [SIGTERM,SIGINT] {
    signal(sig,SIG_IGN)
    let stop=DispatchSource.makeSignalSource(signal:sig,queue:.main)
    stop.setEventHandler{DispatchQueue.main.async {end()}};stop.resume();signals.append(stop)
}
status("starting")
DispatchQueue.main.async {refresh()}
app.run()
