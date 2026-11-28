import type {Metadata} from "next";
import {AuthScreen} from "../auth";
import {workspaceDestination} from "../navigation";

export const metadata: Metadata = {title:"Create an account · ThreatLens AI"};

export default async function SignUpPage({searchParams}: {searchParams: Promise<{next?: string | string[]}>}) {
  const {next} = await searchParams;
  return <AuthScreen destination={workspaceDestination(next)} register/>;
}
