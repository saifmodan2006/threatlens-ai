import {Activity, BellRing, BookOpenCheck, ChartNoAxesCombined, Database, FileSearch, FileText, Fingerprint, Globe2, LayoutGrid, ListChecks, Monitor, Radio, Settings, ShieldAlert, Sparkles, Target, Workflow} from "lucide-react";
export const navigation = [
  {name: "Workspace", items: [
    {id: "", label: "Overview", icon: LayoutGrid, description: "Monitor security activity across your workspace."},
    {id: "live", label: "Live Threat Monitor", icon: Radio, description: "Watch processed telemetry as it reaches the event store."},
    {id: "map", label: "Threat Map", icon: Globe2, description: "Inspect approximate source geography for eligible public addresses."},
    {id: "events", label: "Event Explorer", icon: FileSearch, description: "Find and inspect normalized security evidence."},
  ]},
  {name: "Security operations", items: [
    {id: "alerts", label: "Alerts", icon: BellRing, description: "Triage rule and indicator findings with supporting evidence."},
    {id: "incidents", label: "Incidents", icon: ShieldAlert, description: "Investigate correlated alerts and record analysis."},
    {id: "assets", label: "Monitored Assets", icon: Monitor, description: "Track security activity for systems you are authorized to monitor."},
    {id: "rules", label: "Detection Rules", icon: ListChecks, description: "Manage versioned rules and test them against stored telemetry."},
    {id: "intelligence", label: "Threat Intelligence", icon: Target, description: "Register trusted, expiring indicators for defensive matching."},
  ]},
  {name: "Analytics", items: [
    {id: "analytics", label: "Advanced Analytics", icon: ChartNoAxesCombined, description: "Explore measured distributions, outliers and feature relationships."},
    {id: "quality", label: "Data Quality", icon: Database, description: "Track ingestion validity, completeness and processing failures."},
    {id: "models", label: "ML Laboratory", icon: Workflow, description: "Inspect training evaluation, feature importance and predictions."},
    {id: "reports", label: "Reports", icon: FileText, description: "Generate portable snapshots from stored evidence."},
  ]},
  {name: "Intelligence", items: [
    {id: "analyst", label: "AI Security Analyst", icon: Sparkles, description: "Investigate with read-only summaries grounded in workspace data."},
  ]},
  {name: "Administration", items: [
    {id: "sources", label: "Data Sources", icon: Database, description: "Upload authorized records and manage historical or synthetic replay."},
    {id: "system-health", label: "System Health", icon: Activity, description: "Review service readiness and recent processing jobs."},
    {id: "audit", label: "Audit Logs", icon: Fingerprint, description: "Review recorded administrative and investigation actions."},
    {id: "settings", label: "Settings", icon: Settings, description: "Manage your profile, theme and workspace members."},
  ]},
];
export const sections = navigation.flatMap((group) => group.items);

export const overviewPath = "/overview";

export function sectionPath(id: string) {
  return id ? "/" + id : overviewPath;
}

export function workspaceDestination(value: string | string[] | undefined) {
  const base = "https://threatlens.invalid";
  if (typeof value !== "string" || !value.startsWith("/") || !URL.canParse(value, base)) return overviewPath;
  const {origin, pathname, search, hash} = new URL(value, base);
  if (origin !== base || !sections.some(({id}) => sectionPath(id) === pathname)) return overviewPath;
  return pathname + search + hash;
}

export function authPath(register: boolean, destination: string) {
  const path = register ? "/sign-up" : "/sign-in";
  return destination === overviewPath ? path : path + "?" + new URLSearchParams({next:destination});
}
