import {expect,test,type Page} from "@playwright/test";
import {resolve} from "node:path";

async function captureLanding(page: Page, name: string) {
  if (!process.env.SCREENSHOTS) return;
  const investigation = page.getByRole("img",{name:/Incident investigation with an evidence summary/});
  await investigation.scrollIntoViewIfNeeded();
  await expect.poll(() => investigation.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
  await page.evaluate(() => window.scrollTo(0,0));
  await page.screenshot({path:resolve(process.env.SCREENSHOTS,name),fullPage:true});
}

test("demo user can investigate and export stored evidence",async ({page})=>{
  await page.goto("/");
  await expect(page.getByRole("heading",{name:/See threats.*Follow the evidence/i})).toBeVisible();
  const overview = page.getByRole("img",{name:/ThreatLens security overview/});
  await expect(overview).toBeVisible();
  await expect.poll(() => overview.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
  await captureLanding(page,"landing.png");
  await page.getByRole("banner").getByRole("link",{name:"Sign in",exact:true}).click();
  await expect(page).toHaveURL(/\/sign-in$/);
  await expect(page.getByRole("heading",{name:"Sign in to ThreatLens AI"})).toBeVisible();
  if(process.env.SCREENSHOTS)await page.screenshot({path:resolve(process.env.SCREENSHOTS,"sign-in.png")});
  await page.getByRole("button",{name:"Launch demo workspace"}).click();
  await expect(page).toHaveURL(/\/overview$/);
  await expect(page.getByRole("heading",{name:"Security overview"})).toBeVisible();
  await expect(page.locator(".stat").filter({hasText:"Security events"}).first().locator("strong")).toHaveText("720",{timeout:45000});
  await expect(page.getByRole("img",{name:"Security activity over time"})).toBeVisible();
  await expect(page.getByRole("img",{name:"Security activity over time"}).locator("canvas")).toBeVisible();
  await expect(page.getByText("Live stream",{exact:true})).toBeVisible({timeout:10000});
  if(process.env.SCREENSHOTS)await page.screenshot({path:resolve(process.env.SCREENSHOTS,"overview.png")});
  await page.getByRole("navigation").getByRole("link",{name:"Alerts",exact:true}).click();
  await page.getByLabel("Alert severity").selectOption("critical");
  await page.getByRole("button",{name:/Open Suricata sensor alert/}).first().click();
  await expect(page.getByRole("heading",{name:"Detection evidence"})).toBeVisible();
  await page.getByRole("combobox",{name:"Status",exact:true}).selectOption("acknowledged");
  await page.getByRole("button",{name:"Save changes"}).click();
  await expect(page.getByRole("dialog").getByText("acknowledged",{exact:true}).first()).toBeVisible();
  await page.getByRole("dialog").getByRole("link",{name:/^incident /}).click();
  const [summary] = await Promise.all([
    page.waitForResponse((response)=>response.url().endsWith("/api/v1/ai/incident-summary"),{timeout:25000}),
    page.getByRole("button",{name:"Summarize evidence"}).click(),
  ]);
  expect(summary.ok()).toBeTruthy();
  await expect(page.getByText(/linked alerts, and/)).toBeVisible({timeout:10000});
  if(process.env.SCREENSHOTS)await page.screenshot({path:resolve(process.env.SCREENSHOTS,"investigation.png")});
  const [download] = await Promise.all([page.waitForEvent("download"),page.getByRole("button",{name:"Investigation PDF"}).click()]);
  expect(download.suggestedFilename()).toMatch(/\.pdf$/);
  await page.getByRole("button",{name:"Close",exact:true}).click();
  await page.getByRole("navigation").getByRole("link",{name:"Data Sources",exact:true}).click();
  await page.getByRole("button",{name:"Start replay"}).click();
  await expect(page.getByText(/Replay queued/)).toBeVisible();
  await page.getByRole("navigation").getByRole("link",{name:"Live Threat Monitor",exact:true}).click();
  await expect.poll(async()=>{
    const response=await page.request.get("/api/v1/events?mode=synthetic&limit=1");
    return (await response.json()).total as number;
  },{timeout:16000}).toBeGreaterThan(720);
  await expect(page.getByText(/matching events/)).toBeVisible();
});

test("mobile workspace keeps navigation and filters accessible",async ({page})=>{
  await page.setViewportSize({width:390,height:844});
  await page.goto("/");
  await page.getByRole("link",{name:"Explore the platform"}).click();
  await expect(page).toHaveURL(/#platform$/);
  await expect(page.getByRole("heading",{name:"Get from alert to answer"})).toBeInViewport();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await captureLanding(page,"landing-mobile.png");
  await page.getByRole("link",{name:"Try the demo"}).click();
  await expect(page).toHaveURL(/\/sign-in#demo$/);
  await page.getByRole("button",{name:"Launch demo workspace"}).click();
  await expect(page.getByRole("heading",{name:"Security overview"})).toBeVisible();
  await page.getByRole("button",{name:"Open menu"}).click();
  await page.getByRole("navigation").getByRole("link",{name:"Event Explorer"}).click();
  await expect(page.getByRole("heading",{name:"Event Explorer",exact:true})).toBeVisible();
  await expect(page.getByRole("textbox",{name:"Search security events"})).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("every workspace destination loads with an authorized session",async ({page})=>{
  await page.goto("/sign-in");
  await page.getByRole("button",{name:"Launch demo workspace"}).click();
  await expect(page.getByRole("heading",{name:"Security overview"})).toBeVisible();
  const paths: [string,string][] = [
    ["/live","Live Threat Monitor"],["/map","Threat Map"],["/events","Event Explorer"],["/alerts","Alerts"],
    ["/incidents","Incidents"],["/assets","Monitored Assets"],["/rules","Detection Rules"],["/intelligence","Threat Intelligence"],
    ["/analytics","Advanced Analytics"],["/quality","Data Quality"],["/models","ML Laboratory"],["/reports","Reports"],
    ["/analyst","AI Security Analyst"],["/sources","Data Sources"],["/system-health","System Health"],["/audit","Audit Logs"],["/settings","Settings"],
  ];
  for (const [path,title] of paths) {
    await page.goto(path,{waitUntil:"domcontentloaded"});
    await expect(page.getByRole("heading",{name:title,level:1})).toBeVisible();
    await expect(page.getByRole("main").locator(".panel,.stats,.empty").first()).toBeVisible();
    await expect(page.getByRole("main").getByRole("alert")).toHaveCount(0);
  }
});

test("account routes and protected workspace links preserve the intended destination",async ({page})=>{
  await page.goto("/");
  await page.getByRole("banner").getByRole("link",{name:"Create account"}).click();
  await expect(page).toHaveURL(/\/sign-up$/);
  await expect(page.getByRole("heading",{name:"Create your workspace"})).toBeVisible();
  await expect(page.getByLabel("Organization")).toBeVisible();
  await page.getByRole("link",{name:"Back to home"}).click();
  await expect(page).toHaveURL(/\/$/);

  await page.goto("/events?source=landing-test");
  await expect(page).toHaveURL(/\/sign-in\?next=%2Fevents%3Fsource%3Dlanding-test$/);
  await page.getByRole("button",{name:"Launch demo workspace"}).click();
  await expect(page).toHaveURL(/\/events\?source=landing-test$/);
  await expect(page.getByRole("heading",{name:"Event Explorer",exact:true})).toBeVisible();
  await page.getByRole("navigation").getByRole("link",{name:"Overview",exact:true}).click();
  await expect(page).toHaveURL(/\/overview$/);
  await page.goto("/sign-in?next=%2F%2Fexample.com");
  await expect(page).toHaveURL(/\/overview$/);
  await page.getByRole("button",{name:"Account menu"}).click();
  await page.getByRole("button",{name:"Sign out"}).click();
  await expect(page).toHaveURL(/\/$/);
});

test("analysts can filter events and manage workspace notifications and report schedules",async ({page})=>{
  await page.goto("/sign-in");
  await page.getByRole("button",{name:"Launch demo workspace"}).click();
  await expect(page.getByRole("heading",{name:"Security overview"})).toBeVisible();
  await expect(page.locator(".stat").filter({hasText:"Security events"}).first().locator("strong")).toHaveText("720",{timeout:45000});
  const nav = page.getByRole("navigation",{name:"Workspace navigation"});
  await nav.getByRole("link",{name:"Event Explorer",exact:true}).click();
  await page.getByRole("button",{name:"Advanced filters"}).click();
  const dialog = page.getByRole("dialog",{name:"Advanced event filters"});
  await dialog.getByLabel("Exact asset name").fill("Gateway-01");
  await dialog.getByLabel("Minimum risk").fill("50");
  if(process.env.SCREENSHOTS)await page.screenshot({path:resolve(process.env.SCREENSHOTS,"advanced-filters.png")});
  const [filtered] = await Promise.all([
    page.waitForResponse(response=>response.url().includes("/api/v1/events?")&&response.url().includes("min_risk=50")),
    dialog.getByRole("button",{name:"Apply filters"}).click(),
  ]);
  expect(filtered.ok()).toBeTruthy();
  const results = await filtered.json();
  expect(results.total).toBeGreaterThan(0);
  expect(results.items.every((item:{asset:string;risk:number})=>item.asset==="Gateway-01"&&item.risk>=50)).toBeTruthy();
  await nav.getByRole("link",{name:"Settings",exact:true}).click();
  await page.getByLabel("Minimum severity").selectOption("high");
  await page.getByRole("button",{name:"Save notification preferences"}).click();
  await expect(page.getByText("Preferences saved")).toBeVisible();
  await nav.getByRole("link",{name:"Reports",exact:true}).click();
  const summary = await page.request.post("/api/v1/reports",{data:{}});
  expect(summary.status()).toBe(201);
  const {id} = await summary.json();
  const pdf = await page.request.get(`/api/v1/reports/${id}/download`);
  expect(pdf.headers()["content-type"]).toContain("application/pdf");
  await page.getByRole("button",{name:"Schedule report"}).click();
  await expect(page.getByRole("button",{name:"Remove schedule"})).toBeVisible();
  await page.getByRole("button",{name:"Remove schedule"}).click();
  await expect(page.getByRole("button",{name:"Remove schedule"})).toHaveCount(0);
});
