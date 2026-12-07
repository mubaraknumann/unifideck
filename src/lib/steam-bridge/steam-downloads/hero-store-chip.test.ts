import { describe, expect, it } from "vitest";
import { heroChipCss, storeSvg } from "./hero-store-chip";

describe("hero store chip", () => {
  it("turns a react-icons glyph into standalone SVG markup", () => {
    const svg = storeSvg("epic", "#dcdedf");
    expect(svg).toMatch(/^<svg xmlns="http:\/\/www.w3.org\/2000\/svg" viewBox="[^"]+"/);
    expect(svg).toContain("<path");
    expect(svg).toContain('fill="#dcdedf"');
  });

  it("serialises our own glyph too", () => {
    expect(storeSvg("gamevault", "#fff")).toContain("<path");
  });

  it("keys the rule on the shortcut's hero image and names the store", () => {
    const css = heroChipCss(4020566521, "gog");
    expect(css).toContain('img[src*="/customimages/4020566521_hero"]');
    expect(css).toContain('content: "GOG"');
    expect(css).toContain("data:image/svg+xml,");
  });
});
