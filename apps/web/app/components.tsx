"use client";
import {useEffect, useRef} from "react";
import {ArrowUpRight, ChevronRight, FileSearch, LoaderCircle, X} from "lucide-react";
import {date, format, type Row} from "./client";

export function Badge({value}: {value: unknown}) {
  return <span className={"badge " + String(value ?? "").replace(/[^a-z_]/g, "")}><i/>{format(value)}</span>;
}
export function Empty({text = "No records in this view."}: {text?: string}) {
  return <div className="empty"><FileSearch size={23}/><span>{text}</span></div>;
}
export function ErrorText({error}: {error: unknown}) {
  return error ? <p className="error" role="alert">{error instanceof Error ? error.message : String(error)}</p> : null;
}
export function Loading() {return <div className="empty" role="status"><LoaderCircle className="spin" size={22}/> Loading workspace data</div>;}
export function Panel({title, subtitle, action, children, className = ""}: {title: string; subtitle?: string; action?: React.ReactNode; children: React.ReactNode; className?: string}) {
  return <section className={"panel " + className}><div className="panel-head"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>{action}</div>{children}</section>;
}
export type Column = {key: string; label: string; kind?: "badge" | "date" | "mono"};
export function DataTable({rows, columns, onSelect, empty}: {rows: Row[]; columns: Column[]; onSelect?: (row: Row) => void; empty?: string}) {
  if (!rows.length) return <Empty text={empty}/>;
  return <div className="table-scroll"><table><thead><tr>{columns.map((col) => <th key={col.key}>{col.label}</th>)}{onSelect && <th aria-label="Open"/>}</tr></thead>
    <tbody>{rows.map((row, idx) => <tr key={row.id ?? idx} className={onSelect ? "selectable" : ""} onClick={() => onSelect?.(row)}>
      {columns.map((col) => <td key={col.key} className={col.kind === "mono" || col.kind === "date" ? "mono" : ""}>
        {col.kind === "badge" ? <Badge value={row[col.key]}/> : col.kind === "date" ? date(row[col.key]) : format(row[col.key])}</td>)}
      {onSelect && <td><button className="quiet icon-btn" aria-label={"Open " + format(row.title ?? row.name ?? row.id)} onClick={(e) => {e.stopPropagation(); onSelect(row);}}><ChevronRight size={16}/></button></td>}
    </tr>)}</tbody></table></div>;
}
export function Modal({title, children, close, drawer = false}: {title: string; children: React.ReactNode; close: () => void; drawer?: boolean}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  return <dialog ref={ref} className={drawer ? "drawer" : ""} aria-label={title} onCancel={close} onClick={(event) => {if (event.target === event.currentTarget) close();}}>
    <div className="dialog-inner"><div className="dialog-head"><h2>{title}</h2><button onClick={close} className="quiet icon-btn" aria-label="Close"><X size={18}/></button></div>{children}</div>
  </dialog>;
}
export function ExternalAction({href, children}: {href: string; children: React.ReactNode}) {
  return <a className="button subtle" href={href}>{children}<ArrowUpRight size={14}/></a>;
}
export function StatGrid({items}: {items: {label: string; value: unknown; hint?: string; icon?: React.ReactNode; tone?: string}[]}) {
  return <div className="stats">{items.map(({label, value, hint, icon, tone}) => <section key={label} className={"stat " + (tone ?? "")}>
    <div className="stat-label"><span>{label}</span>{icon && <span className="stat-icon">{icon}</span>}</div>
    <strong>{format(value)}</strong>{hint && <small>{hint}</small>}
  </section>)}</div>;
}
export function JsonView({data}: {data: unknown}) {
  return <pre className="json">{JSON.stringify(data, null, 2)}</pre>;
}
