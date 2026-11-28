import {notFound} from "next/navigation";
import {Workspace} from "../workspace";
import {sections} from "../navigation";
export default async function Page({params}: {params: Promise<{section: string}>}) {
  const {section} = await params;
  if (!sections.some((item) => item.id === section)) notFound();
  return <Workspace section={section}/>;
}
