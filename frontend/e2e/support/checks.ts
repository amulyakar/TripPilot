/**
 * Reusable accessibility and layout checks. Axe is not installed, so these are
 * the handful of rules that matter most here, written against what the browser
 * itself computes (Playwright's accessibility tree for names, the DOM for the rest).
 */
import type { Locator, Page } from '@playwright/test';

const CONTROL_ROLES = [
  'button',
  'link',
  'textbox',
  'searchbox',
  'combobox',
  'checkbox',
  'radio',
  'switch',
  'slider',
  'spinbutton',
  'tab',
  'menuitem',
];

/**
 * Controls on the page with no accessible name, read from the browser's own
 * accessibility tree (an unnamed control prints as a bare role in the snapshot).
 * Returns the offending snapshot lines; an empty list means every control is named.
 */
export async function unnamedControls(scope: Locator): Promise<string[]> {
  const snapshot = await scope.ariaSnapshot();
  const bare = new RegExp(`^\\s*- (${CONTROL_ROLES.join('|')})((?: \\[[^\\]]+\\])*)(?::.*)?$`);
  return snapshot
    .split('\n')
    .filter((line) => bare.test(line) && !line.includes('"'))
    .map((line) => line.trim());
}

/**
 * Heading problems on the page: exactly one `h1`, it comes first, and no level
 * is skipped on the way down (h1 to h3). Hidden headings are ignored; visually
 * hidden (sr-only) ones count, because a screen reader reads them.
 */
export async function headingProblems(page: Page): Promise<string[]> {
  const headings = await page.evaluate(() =>
    Array.from(document.querySelectorAll<HTMLElement>('h1,h2,h3,h4,h5,h6,[role="heading"]'))
      .filter((el) => el.checkVisibility() && !el.closest('[aria-hidden="true"],[inert]'))
      .map((el) => ({
        level: el.getAttribute('aria-level') ? Number(el.getAttribute('aria-level')) : Number(el.tagName[1]),
        text: (el.textContent ?? '').replace(/\s+/g, ' ').trim().slice(0, 48),
      })),
  );
  const problems: string[] = [];
  const h1s = headings.filter((h) => h.level === 1);
  if (h1s.length !== 1) problems.push(`expected one h1, found ${h1s.length}`);
  if (headings.length && headings[0].level !== 1) {
    problems.push(`the first heading is an h${headings[0].level} ("${headings[0].text}"), before the h1`);
  }
  let previous = 0;
  for (const heading of headings) {
    if (previous && heading.level > previous + 1) {
      problems.push(`h${previous} jumps to h${heading.level} ("${heading.text}")`);
    }
    previous = heading.level;
  }
  return problems;
}

/** Page width problems: anything that makes the document scroll sideways. */
export async function horizontalOverflow(page: Page): Promise<{ scrollWidth: number; innerWidth: number; culprits: string[] }> {
  return page.evaluate(() => {
    const innerWidth = window.innerWidth;
    const scrollWidth = Math.max(document.documentElement.scrollWidth, document.body.scrollWidth);
    const culprits: string[] = [];
    if (scrollWidth > innerWidth) {
      for (const el of Array.from(document.querySelectorAll<HTMLElement>('body *'))) {
        const rect = el.getBoundingClientRect();
        if (rect.width > 0 && rect.right > innerWidth + 1) {
          culprits.push(`${el.tagName.toLowerCase()}${el.className ? '.' + String(el.className).split(' ')[0] : ''} right=${Math.round(rect.right)}`);
          if (culprits.length >= 6) break;
        }
      }
    }
    return { scrollWidth, innerWidth, culprits };
  });
}

/**
 * Does the focused element show where focus is? An outline, or a ring (box-shadow)
 * on the element or on the wrapper that draws it (an input's box lights up with
 * `focus-within`).
 */
export async function focusIndicator(page: Page): Promise<{ visible: boolean; description: string }> {
  return page.evaluate(() => {
    let el: Element | null = document.activeElement;
    if (!el || el === document.body) return { visible: false, description: 'nothing is focused' };
    const label = `${el.tagName.toLowerCase()}${el.getAttribute('aria-label') ? `[${el.getAttribute('aria-label')}]` : ''}`;
    // A skip link is hidden until it is focused; appearing is its indicator.
    const box = el.getBoundingClientRect();
    if (/^Skip to /.test(el.textContent ?? '') && box.width > 10 && box.height > 10) return { visible: true, description: label };
    for (let depth = 0; el && depth < 4; depth += 1, el = el.parentElement) {
      const style = getComputedStyle(el);
      const outline = style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) > 0;
      const ring = style.boxShadow !== 'none' && /rgba?\(/.test(style.boxShadow);
      // Skip the "shadow-inset" every field carries: a focus ring is a spread, not an inset.
      const spread = ring && style.boxShadow.split(/,(?![^(]*\))/).some((s) => !/inset/.test(s));
      if (outline || spread) return { visible: true, description: label };
    }
    return { visible: false, description: label };
  });
}

/** Reads the focused element's accessible-ish description for failure messages. */
export async function activeLabel(page: Page): Promise<string> {
  return page.evaluate(() => {
    const el = document.activeElement as HTMLElement | null;
    if (!el || el === document.body) return 'body';
    const name = el.getAttribute('aria-label') || el.textContent?.trim().slice(0, 40) || el.getAttribute('placeholder') || '';
    return `${el.tagName.toLowerCase()}${el.getAttribute('role') ? `[role=${el.getAttribute('role')}]` : ''} "${name}"`;
  });
}

/**
 * Words the product promises never to show a traveller. Flight numbers such as
 * "AI 882" (Air India) are removed first; they are data, not wording.
 */
export const FORBIDDEN_WORDING = /\b(tokens?|models?|LLMs?|agents?|Groq|Llama|GPT|openai|artificial intelligence|machine learning|A\.I\.|AI)\b/gi;

export function forbiddenWords(text: string): string[] {
  const withoutFlightNumbers = text.replace(/\b[A-Z0-9]{2}\s?\d{2,4}\b/g, ' ');
  return Array.from(withoutFlightNumbers.matchAll(FORBIDDEN_WORDING)).map((match) => {
    const at = match.index ?? 0;
    return `"${match[0]}" in "…${withoutFlightNumbers.slice(Math.max(0, at - 30), at + 30).replace(/\s+/g, ' ')}…"`;
  });
}

/**
 * Press Tab from the top of the page and report every stop, until focus leaves
 * the document (it lands on the body again) or `max` presses. Each stop says
 * what was focused and whether it shows a focus indicator.
 */
export async function tabStops(page: Page, max = 40): Promise<Array<{ label: string; visible: boolean }>> {
  const stops: Array<{ label: string; visible: boolean }> = [];
  for (let press = 0; press < max; press += 1) {
    await page.keyboard.press('Tab');
    const label = await activeLabel(page);
    if (label === 'body') break;
    stops.push({ label, visible: (await focusIndicator(page)).visible });
  }
  return stops;
}
