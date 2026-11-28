import Image from "next/image";
import Link from "next/link";
import {Activity, ArrowDown, ArrowRight, ArrowUpRight, FileSearch, Layers3, Radio, ShieldCheck, Sparkles} from "lucide-react";
import "./landing.css";

const highlights = [
  {
    icon: Radio,
    title: "Monitor live activity",
    description: "Bring authorized telemetry into one view. Filter events by source or severity and spot changes as new activity arrives.",
  },
  {
    icon: FileSearch,
    title: "Investigate with evidence",
    description: "Trace an alert to the events, assets, and detection rules behind it. Link related findings into an incident for review.",
  },
  {
    icon: Sparkles,
    title: "Summarize and report",
    description: "Get a read-only AI summary grounded in stored records. Follow the linked evidence and export investigation reports for handoff.",
  },
];

const workflow = [
  {icon: Radio, title:"Collect", description:"Upload authorized logs or start a replay with synthetic telemetry."},
  {icon: Activity, title:"Triage", description:"Use severity, risk, and related alerts to decide what needs a closer look."},
  {icon: ShieldCheck, title:"Investigate", description:"Review the evidence timeline, record your findings, and share a PDF."},
];

function Wordmark() {
  return <Link className="landing-wordmark" href="/" aria-label="ThreatLens AI home">
    <Image src="/mark.svg" alt="" width={36} height={36} unoptimized/>
    <span>ThreatLens <em>AI</em></span>
  </Link>;
}

export default function Home() {
  return <div className="landing">
    <a className="skip" href="#landing-main">Skip to content</a>
    <header className="landing-header">
      <div className="landing-width landing-header-inner">
        <Wordmark/>
        <nav className="landing-nav" aria-label="On this page">
          <a href="#platform">Platform</a><a href="#workflow">Workflow</a><a href="#performance">Performance</a>
        </nav>
        <div className="landing-header-actions">
          <Link className="landing-sign-in" href="/sign-in">Sign in</Link>
          <Link className="landing-button landing-button-small landing-button-outline" href="/sign-up">Create account <ArrowUpRight size={15} aria-hidden="true"/></Link>
        </div>
      </div>
    </header>
    <main id="landing-main">
      <section className="landing-hero" aria-labelledby="landing-title">
        <div className="landing-width landing-hero-inner">
          <div className="landing-hero-copy">
            <p className="landing-kicker"><span aria-hidden="true"/> Security operations platform</p>
            <h1 id="landing-title">See threats.<br/>Follow the <em>evidence.</em></h1>
            <p className="landing-lead">ThreatLens AI brings live security telemetry, detection, and incident investigation into one workspace so your team can see what happened and decide what to do next.</p>
            <div className="landing-actions">
              <Link className="landing-button landing-button-primary" href="/sign-up">Create account <ArrowRight size={18} aria-hidden="true"/></Link>
              <a className="landing-button landing-button-outline" href="#platform">Explore the platform <ArrowDown size={17} aria-hidden="true"/></a>
            </div>
          </div>
          <figure className="landing-preview">
            <figcaption className="landing-preview-caption"><span><Activity size={16} aria-hidden="true"/> Security overview</span><span>Synthetic demo data</span></figcaption>
            <Image src="/previews/overview.png" alt="ThreatLens security overview with activity charts, alert severity, and recent alerts" width={1440} height={1000} sizes="(max-width: 750px) 94vw, (max-width: 1000px) 88vw, (max-width: 1400px) 56vw, 750px" preload/>
          </figure>
        </div>
      </section>

      <section id="platform" className="landing-section landing-width" aria-labelledby="platform-title">
        <p className="landing-kicker"><Layers3 size={16} aria-hidden="true"/> Platform</p>
        <h2 id="platform-title">Get from alert to answer</h2>
        <p className="landing-section-lead">See what changed, review the evidence, and give your team a clear account of what happened.</p>
        <div className="landing-highlights">
          {highlights.map(({icon: Icon, title, description}) => <article key={title}>
            <span className="landing-icon"><Icon size={23} aria-hidden="true"/></span>
            <h3>{title}</h3>
            <p>{description}</p>
          </article>)}
        </div>
      </section>

      <section id="workflow" className="landing-workflow" aria-labelledby="workflow-title">
        <div className="landing-section landing-width landing-workflow-inner">
          <div>
            <p className="landing-kicker"><FileSearch size={16} aria-hidden="true"/> Investigation workflow</p>
            <h2 id="workflow-title">Follow the trail from event to incident</h2>
            <ol className="landing-steps">
              {workflow.map(({icon: Icon, title, description}) => <li key={title}>
                <span className="landing-icon"><Icon size={20} aria-hidden="true"/></span>
                <div><h3>{title}</h3><p>{description}</p></div>
              </li>)}
            </ol>
          </div>
          <figure className="landing-preview landing-investigation">
            <figcaption className="landing-preview-caption"><span><FileSearch size={16} aria-hidden="true"/> Incident evidence</span><span>Synthetic demo data</span></figcaption>
            <Image src="/previews/investigation.png" alt="Incident investigation with an evidence summary, linked alerts, and a timeline" width={1440} height={1000} sizes="(max-width: 850px) 96vw, 900px"/>
          </figure>
        </div>
      </section>

      <section id="performance" className="landing-section landing-width" aria-labelledby="performance-title">
        <p className="landing-kicker"><Activity size={16} aria-hidden="true"/> Performance</p>
        <h2 id="performance-title">Tested with live ingestion</h2>
        <p className="landing-section-lead">A 60-second load test measured all-time dashboard responses while the system ingested 100 events per second.</p>
        <dl className="landing-metrics">
          <div><dt>Starting event records</dt><dd>1 million</dd></div>
          <div><dt>Concurrent dashboard clients</dt><dd>32</dd></div>
          <div><dt>Dashboard response time, p95</dt><dd>0.843<span> s</span></dd></div>
        </dl>
      </section>

      <section className="landing-width landing-invitation" aria-labelledby="invitation-title">
        <div>
          <h2 id="invitation-title">See it in action</h2>
          <p>Use the demo workspace to review alerts and investigate incidents with synthetic data.</p>
        </div>
        <Link className="landing-button landing-button-primary" href="/sign-in#demo">Try the demo <ArrowRight size={18} aria-hidden="true"/></Link>
      </section>
    </main>
    <footer className="landing-width landing-footer">
      <Wordmark/>
      <nav aria-label="Footer"><Link href="/sign-in">Sign in</Link><Link href="/sign-up">Create account</Link></nav>
    </footer>
  </div>;
}
