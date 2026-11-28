"use client";

import {useEffect, useState} from "react";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {QueryClient, QueryClientProvider} from "@tanstack/react-query";
import {Activity, ArrowLeft, ArrowRight, ShieldCheck} from "lucide-react";
import {api, post, useData, type User} from "./client";
import {Brand} from "./brand";
import {ErrorText} from "./components";
import {authPath} from "./navigation";

type AuthProps = {register?: boolean; destination: string};

export function AuthScreen(props: AuthProps) {
  const [client] = useState(() => new QueryClient());
  return <QueryClientProvider client={client}><AuthForm {...props}/></QueryClientProvider>;
}

function AuthForm({register = false, destination}: AuthProps) {
  const router = useRouter();
  const [working, setWorking] = useState("");
  const [error, setError] = useState<unknown>(null);
  const options = useData<{demo_enabled:boolean;registration_enabled:boolean;password_reset_enabled:boolean;public_demo:boolean}>("/auth/options");
  const publicDemo = options.data?.public_demo === true;
  const registrationUnavailable = register && options.data?.registration_enabled === false;

  useEffect(() => {
    const controller = new AbortController();
    void api<User>("/auth/me",{signal:controller.signal}).then(() => {
      if (!controller.signal.aborted) router.replace(destination);
    }).catch(() => {});
    return () => controller.abort();
  }, [destination, router]);

  async function submit(kind: string, payload?: object) {
    setError(null);
    setWorking(kind);
    try {
      await post("/auth/" + kind, payload);
      router.replace(destination);
    } catch (error) {
      setError(error);
      setWorking("");
    }
  }

  return <main className="auth">
    <aside className="auth-brand" aria-hidden="true">
      <Brand/>
      <div className="auth-illustration"><div className="orbit o1"/><div className="orbit o2"/><div className="orbit o3"/><div className="orbital north"/><div className="orbital east"/><div className="orbital west"/><img src="/mark.svg" width="96" height="96" alt=""/></div>
      <div className="auth-story"><span className="eyebrow"><i/> SECURITY OPERATIONS</span><h2>See threats.<br/>Understand risks.<br/><em>Stay ahead.</em></h2><p>Real-time telemetry, detection and investigation in one security workspace.</p></div>
    </aside>
    <section className="auth-side">
      <div className="auth-form">
        <div className="auth-mobile"><Brand/></div>
        <Link className="text-btn auth-home" href="/"><ArrowLeft size={15}/> Back to home</Link>
        <div className="auth-start"><ShieldCheck size={24}/></div>
        <h1>{register ? "Create your workspace" : "Sign in to ThreatLens AI"}</h1>
        <p>{publicDemo ? "This public demo uses synthetic data and temporary workspaces." : registrationUnavailable ? "Account creation is disabled on this deployment. Contact your workspace administrator for access." : register ? "Set up an organization for authorized security monitoring." : "Access your security operations workspace."}</p>
        {!registrationUnavailable && !publicDemo && <form className="form" onSubmit={event => {
          event.preventDefault();
          void submit(register ? "register" : "login", Object.fromEntries(new FormData(event.currentTarget)));
        }}>
          {register && <label>Organization<input name="organization" minLength={2} maxLength={120} required autoComplete="organization"/></label>}
          <label>Email address<input name="email" type="email" placeholder="you@organization.com" required autoComplete="username"/></label>
          <label>Password<input name="password" type="password" required minLength={12} autoComplete={register ? "new-password" : "current-password"} placeholder={register ? "At least 12 characters" : "Enter your password"}/></label>
          <button className="button primary full" disabled={Boolean(working)}>{working && working !== "demo" ? "Working…" : register ? "Create workspace" : "Sign in"}<ArrowRight size={17}/></button>
        </form>}
        <ErrorText error={error || options.error}/>
        {!register && options.data?.password_reset_enabled && <Link className="text-btn" href="/reset-password">Forgot password?</Link>}
        {(register || options.data?.registration_enabled) && <Link className="text-btn" href={authPath(!register, destination)}>{register ? "Already have a workspace? Sign in" : "New to ThreatLens? Create a workspace"}</Link>}
        <div id="demo">
          {options.data?.demo_enabled && <div className="auth-demo"><button className="button full" disabled={Boolean(working)} onClick={() => void submit("demo")}><Activity size={17}/>{working === "demo" ? "Preparing demo…" : "Launch demo workspace"}<ArrowRight size={16}/></button><p>Explore with clearly labeled synthetic telemetry.</p></div>}
        </div>
      </div>
    </section>
  </main>;
}
