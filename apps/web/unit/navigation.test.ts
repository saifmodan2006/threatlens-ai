import {describe, expect, it} from "vitest";
import {authPath, overviewPath, sectionPath, workspaceDestination} from "../app/navigation";

describe("workspace navigation", () => {
  it("builds the overview and named workspace paths", () => {
    expect(sectionPath("")).toBe(overviewPath);
    expect(sectionPath("events")).toBe("/events");
  });

  it("keeps the query and fragment on return from sign-in", () => {
    const destination = "/events?record=abc#details";
    expect(workspaceDestination(destination)).toBe(destination);
    expect(authPath(false,destination)).toBe("/sign-in?next=%2Fevents%3Frecord%3Dabc%23details");
    expect(authPath(true,overviewPath)).toBe("/sign-up");
  });

  it.each([undefined, ["/events"], "https://example.test/events", "//example.test/events",
    "/\\example.test/events", "//[", "/sign-up", "/api/v1/events", "/unrecognized"])("safely handles %j", candidate => {
    expect(workspaceDestination(candidate)).toBe(overviewPath);
  });
});
