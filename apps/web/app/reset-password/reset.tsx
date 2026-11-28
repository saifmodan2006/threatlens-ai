"use client";

import {useEffect, useState} from "react";
import Link from "next/link";
import {post} from "../client";
import {Brand} from "../brand";
import {ErrorText} from "../components";

export function ResetPassword() {
  const [token, setToken] = useState("");
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    const candidate = window.location.hash.slice(1);
    if (candidate) {
      setToken(candidate);
      window.history.replaceState(null, "", window.location.pathname);
    }
    setReady(true);
  }, []);
  const action = token ? "Set a new password" : "Request a reset link";
  return <main className="boot"><section className="auth-form">
    <Brand/>
    <h1>{action}</h1>
    {!notice && ready && <form className="form" onSubmit={async event => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      setBusy(true);
      setError(null);
      try {
        if (token) {
          await post("/auth/password-reset/confirm", {token,password:form.get("password")});
          setNotice("Password updated. You can sign in with your new password.");
        } else {
          const result = await post<{message:string}>("/auth/password-reset", {email:form.get("email")});
          setNotice(result.message);
        }
      } catch (failure) {
        setError(failure);
      } finally {
        setBusy(false);
      }
    }}>
      {token ? <label>New password<input autoComplete="new-password" name="password" type="password" minLength={12} maxLength={128} required/></label>
        : <label>Email address<input autoComplete="email" name="email" type="email" maxLength={254} required/></label>}
      <button className="button primary" disabled={busy}>{busy ? "Working…" : action}</button>
    </form>}
    {notice && <p role="status">{notice}</p>}
    <ErrorText error={error}/>
    <Link href="/sign-in" className="text-btn">Back to sign in</Link>
  </section></main>;
}
