import type {Metadata} from "next";
import "@fontsource-variable/geist";
import "./style.css";

export const metadata: Metadata = {
  title: "ThreatLens AI · Security Operations",
  description: "Real-time cybersecurity analytics and evidence-driven investigation.",
  icons: {icon: "/mark.svg"},
};
export default function Layout({children}: Readonly<{children: React.ReactNode}>) {
  return <html lang="en"><body>{children}</body></html>;
}
