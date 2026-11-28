import type {Metadata} from "next";
import {ResetPassword} from "./reset";

export const metadata: Metadata = {title:"Reset your password · ThreatLens AI",robots:{index:false,follow:false}};

export default function ResetPasswordPage() {
  return <ResetPassword/>;
}
