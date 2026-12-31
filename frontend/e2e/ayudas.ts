import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

export async function sinErroresDeAccesibilidad(page: Page) {
  // Las animaciones de entrada dejan el texto a medio aparecer y falsean el contraste
  // Las que están dentro de un <details> cerrado no avanzan hasta que se abre
  await page.evaluate(() => Promise.allSettled(document.getAnimations()
    .filter((a) => a.effect?.getComputedTiming().iterations !== Infinity && (a.effect as KeyframeEffect).target?.checkVisibility()).map((a) => a.finished)).then(() => undefined));
  const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect.soft(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(", ")}`)).toEqual([]);
}

export async function cabe(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
}
