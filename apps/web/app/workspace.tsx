"use client";
import {useEffect, useRef, useState} from "react";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {QueryClient, QueryClientProvider, useQueryClient} from "@tanstack/react-query";
import {Bell, ChevronDown, ChevronRight, ChevronsUpDown, Crosshair, LogOut, Menu, PanelLeftClose, Search} from "lucide-react";
import {api, date, format, post, useData, type Row, type User} from "./client";
import {Badge, Empty, ErrorText, Loading, Modal} from "./components";
import {Dashboard} from "./dashboard";
import {authPath, navigation, sectionPath, sections} from "./navigation";
import {Brand} from "./brand";
import {Section} from "./sections";

export function Workspace({section = ""}: {section?: string}) {
  const [client] = useState(() => new QueryClient({defaultOptions:{queries:{refetchOnWindowFocus:false,staleTime:1500}}}));
  return <QueryClientProvider client={client}><Shell section={section}/></QueryClientProvider>;
}

function Shell({section}: {section: string}) {
  const qc = useQueryClient();
  const router = useRouter();
  const [viewer, setViewer] = useState<User | null | undefined>();
  const signingOut = useRef(false);
  const [collapsed, setCollapsed] = useState(false);
  const [mobile, setMobile] = useState(false);
  const [activeModal, setActiveModal] = useState<"command" | "notifications" | "profile" | null>(null);
  const [command, setCommand] = useState("");
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const title = sections.find(item => item.id === section);
  const available = sections.filter(item=>item.id !== "audit" || viewer?.role === "admin");
  useEffect(() => {
    let active = true;
    void api<User>("/auth/me").then(user=>{if(active) setViewer(user);},()=>{if(active) setViewer(null);});
    const expired = () => {
      if (signingOut.current) return;
      qc.clear();
      setViewer(null);
    };
    window.addEventListener("threatlens-expired", expired);
    return () => {active=false;window.removeEventListener("threatlens-expired", expired);};
  }, [qc]);
  useEffect(() => {
    if (viewer === null) {
      const {pathname, search, hash} = window.location;
      router.replace(authPath(false, pathname + search + hash));
    }
  }, [router, viewer]);
  useEffect(() => {
    if (!viewer) return;
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;
    let socket: WebSocket;
    void api<{theme:string}>("/preferences").then(p=>{if(!disposed) document.documentElement.dataset.theme=p.theme;}).catch(()=>{});
    const connect = () => {
      socket = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://")+location.host+"/ws/events");
      socket.onopen = () => {if(!disposed) setConnected(true);};
      socket.onmessage = () => {
        if(!disposed) window.dispatchEvent(new Event("threatlens-event"));
      };
      socket.onclose = () => {if(!disposed) {setConnected(false); timer=setTimeout(connect,4500);}};
    };
    connect();
    const shortcut = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase()==="k") {e.preventDefault();setActiveModal("command");}
    };
    window.addEventListener("keydown",shortcut);
    return () => {disposed=true; socket?.close(); clearTimeout(timer);setConnected(false);window.removeEventListener("keydown",shortcut);delete document.documentElement.dataset.theme;};
  }, [viewer]);
  async function signOut() {
    if (signingOut.current) return;
    signingOut.current = true;
    try {
      await post("/auth/logout");
      qc.clear();
      setActiveModal(null);
      router.replace("/");
    } catch (error) {
      signingOut.current = false;
      setError(error);
    }
  }
  if (!viewer) return <main className="boot"><Brand/><Loading/></main>;
  return <div className={"shell "+(collapsed?"collapsed ":"")+(mobile?"mobile-open":"")}>
    <a className="skip" href="#main">Skip to content</a>
    {mobile && <button className="mobile-backdrop" onClick={()=>setMobile(false)} aria-label="Close menu"/>}
    <aside className="sidebar">
      <div className="sidebar-brand"><Brand/><button className="quiet icon-btn collapse-btn" onClick={()=>setCollapsed(!collapsed)} aria-label={collapsed?"Expand navigation":"Collapse navigation"}><PanelLeftClose size={17}/></button></div>
      <button className="work-selector" title={viewer.name} onClick={()=>setActiveModal("profile")}><span className="work-icon"><Crosshair size={16}/></span><span><strong>{viewer.name}</strong><small>{viewer.email.startsWith("demo-")?"Synthetic telemetry":"Security workspace"}</small></span><ChevronsUpDown size={15}/></button>
      <nav aria-label="Workspace navigation">{navigation.map(group=><div className="nav-group" key={group.name}><div className="nav-label">{group.name}</div>
        {group.items.filter(item=>available.includes(item)).map(item=><Link key={item.id} href={sectionPath(item.id)} title={item.label} className={item.id===section?"selected":""} aria-current={item.id===section?"page":undefined} onClick={()=>setMobile(false)}><item.icon size={17}/><span>{item.label}</span></Link>)}</div>)}</nav>
      <div className="sidebar-end"><span className="live-pill"><i/>{connected?"Stream connected":"Stream standby"}</span></div>
    </aside>
    <div className="main-shell"><header className="topbar">
      <div className="breadcrumbs"><button className="quiet icon-btn mobile-menu" aria-label="Open menu" onClick={()=>setMobile(true)}><Menu size={21}/></button><span>Workspace</span><ChevronRight size={13}/><strong>{title?.label}</strong></div>
      <div className="top-actions"><button className="search-btn" onClick={()=>{setCommand("");setActiveModal("command");}}><Search size={16}/><span>Find a page</span><kbd>Ctrl K</kbd></button>
      <button className="quiet icon-btn" aria-label="Notifications" onClick={()=>setActiveModal("notifications")}><Bell size={19}/></button>
      <button className="profile-btn" aria-label="Account menu" onClick={()=>setActiveModal("profile")}><span>{viewer.name.slice(0,2).toUpperCase()}</span><ChevronDown size={13}/></button></div>
    </header>
    <main id="main" className="content">
        {section === "" ? <Dashboard connection={connected}/> : <>
          <div className="hero section-hero"><div><span className="eyebrow"><i/>{navigation.find(group=>group.items.some(item=>item.id===section))?.name.toUpperCase()}</span><h1>{title?.label}</h1><p>{title?.description}</p></div></div>
          <Section key={section} id={section} user={viewer} connection={connected}/>
        </>}
    </main>
    <footer className="app-footer"><span>ThreatLens AI</span><span>Timestamps displayed in UTC</span></footer></div>
    {activeModal==="command" && <Modal title="Find a page" close={()=>setActiveModal(null)}><input className="command-input" autoFocus placeholder="Search workspace pages" aria-label="Search workspace pages" value={command} onChange={e=>setCommand(e.target.value)} onKeyDown={e=>{if(e.key==="Enter"){const item=available.find(s=>s.label.toLowerCase().includes(command.toLowerCase()));if(item){router.push(sectionPath(item.id));setActiveModal(null);}}}}/><div className="command-list">
      {available.filter(item=>item.label.toLowerCase().includes(command.toLowerCase())).map(item=><Link href={sectionPath(item.id)} key={item.id} onClick={()=>setActiveModal(null)}><item.icon size={16}/>{item.label}<ChevronRight size={15}/></Link>)}</div></Modal>}
    {activeModal==="notifications" && <Modal title="Notifications" close={()=>setActiveModal(null)} drawer><Notifications/></Modal>}
    {activeModal==="profile" && <Modal title="Your account" close={()=>setActiveModal(null)}><div className="profile-details"><strong>{viewer.name}</strong><span>{viewer.email}</span><Badge value={viewer.role}/></div><ErrorText error={error}/><button className="button" onClick={()=>void signOut()}><LogOut size={15}/> Sign out</button></Modal>}
  </div>;
}

function Notifications() {
  const result = useData<Row[]>("/notifications",10000);
  const [error,setError]=useState<unknown>(null);
  return <><ErrorText error={result.error||error}/>{result.isPending && <Loading/>}
    {result.data?.length ? <div className="notice-list">{result.data.map(item=><article key={item.id}><div><Badge value={item.severity}/><small>{date(item.created)} UTC</small></div><h3>{format(item.title)}</h3>
      {!item.read&&<button className="text-btn" onClick={()=>void post("/notifications/"+item.id,undefined,"PATCH").then(()=>result.refetch()).catch(setError)}>Mark as read</button>}</article>)}</div> : !result.isPending&&<Empty text="You’re all caught up."/>}</>;
}
