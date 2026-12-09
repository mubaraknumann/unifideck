/**
 * The access badges a Microsoft tile shows, in order: Game Pass, Cloud, PC.
 * React here is the test stub, so the component yields a descriptor and
 * nothing renders; enough to pin what it shows.
 */
import { describe, expect, it } from "vitest";
import { ACCESS_BADGE_ATTR, AccessBadges, accessKinds } from "./tile-access-badge";

type El = { props: Record<string, unknown> & { children?: unknown } } | null;

describe("access badges", () => {
  it("lists Game Pass, then Cloud, then PC", () => {
    expect(accessKinds({ gamePass: true, cloud: true, pc: true })).toEqual(["gamepass", "cloud", "pc"]);
    expect(accessKinds({ gamePass: false, cloud: false, pc: true })).toEqual(["pc"]);
  });

  it("marks the badge with the kinds it shows", () => {
    const el = AccessBadges({ access: { gamePass: true, cloud: false, pc: true } }) as El;
    expect(el?.props[ACCESS_BADGE_ATTR]).toBe("gamepass,pc");
  });

  it("shows nothing when there is nothing to say", () => {
    expect(AccessBadges({ access: { gamePass: false, cloud: false, pc: false } })).toBeNull();
  });
});
