/**
 * Citations in the written report.
 *
 * The written report cites facts with a source number in square brackets,
 * `... INR 9,765 per person [201]`, and ends with a `## Sources` list. The page
 * turns each number into a chip that jumps to the matching entry in its own
 * Sources list, so the trailing markdown section is dropped from the rendered
 * report (it would be a second, non-interactive copy).
 *
 * A number with no matching source is left as plain text: a chip that goes
 * nowhere would be a small lie.
 */

/** `[201]`, or `[201, 202]` / `[201,202]` for several at once. */
const CITATION = /\[(\d{1,5}(?:\s*,\s*\d{1,5})*)\]/g;

/** The `href` the remark plugin gives a citation link; the `a` renderer keys off it. */
export const CITE_PREFIX = '#cite-';

interface MdNode {
  type: string;
  value?: string;
  url?: string;
  title?: string | null;
  children?: MdNode[];
}

/** Nodes whose text must not be touched: code, existing links and raw html. */
const SKIP = new Set(['code', 'inlineCode', 'link', 'linkReference', 'definition', 'html']);

function splitText(value: string, known: ReadonlySet<number>): MdNode[] | null {
  const out: MdNode[] = [];
  let last = 0;
  let changed = false;
  for (const match of value.matchAll(CITATION)) {
    const numbers = match[1].split(',').map((n) => Number(n.trim()));
    // Only rewrite the bracket if every number in it is a known source.
    if (!numbers.every((n) => known.has(n))) continue;
    const start = match.index ?? 0;
    if (start > last) out.push({ type: 'text', value: value.slice(last, start) });
    numbers.forEach((n, i) => {
      if (i > 0) out.push({ type: 'text', value: ' ' });
      out.push({
        type: 'link',
        url: `${CITE_PREFIX}${n}`,
        title: null,
        children: [{ type: 'text', value: String(n) }],
      });
    });
    last = start + match[0].length;
    changed = true;
  }
  if (!changed) return null;
  if (last < value.length) out.push({ type: 'text', value: value.slice(last) });
  return out;
}

function walk(node: MdNode, known: ReadonlySet<number>): void {
  if (!node.children || SKIP.has(node.type)) return;
  const next: MdNode[] = [];
  for (const child of node.children) {
    if (child.type === 'text' && typeof child.value === 'string') {
      next.push(...(splitText(child.value, known) ?? [child]));
    } else {
      walk(child, known);
      next.push(child);
    }
  }
  node.children = next;
}

/** A remark plugin (pass to `remarkPlugins`) that links `[n]` to `#cite-n`. */
export function remarkCitations(known: ReadonlySet<number>) {
  return () => (tree: MdNode) => walk(tree, known);
}

/** Every distinct citation number the text uses, in order of first use. */
export function citationNumbers(markdown: string): number[] {
  const seen: number[] = [];
  for (const match of markdown.matchAll(CITATION)) {
    for (const part of match[1].split(',')) {
      const n = Number(part.trim());
      if (!seen.includes(n)) seen.push(n);
    }
  }
  return seen;
}

const SOURCES_HEADING = /^#{1,6}\s*sources\s*$/i;
const ANY_HEADING = /^(#{1,6})\s+\S/;

interface SourcesSection {
  start: number;
  end: number;
}

function findSourcesSection(lines: string[]): SourcesSection | null {
  let inFence = false;
  for (let i = 0; i < lines.length; i++) {
    if (/^\s*```/.test(lines[i])) inFence = !inFence;
    if (inFence || !SOURCES_HEADING.test(lines[i].trim())) continue;
    const level = lines[i].trim().match(/^#+/)![0].length;
    let end = lines.length;
    for (let j = i + 1; j < lines.length; j++) {
      const heading = ANY_HEADING.exec(lines[j]);
      if (heading && heading[1].length <= level) {
        end = j;
        break;
      }
    }
    return { start: i, end };
  }
  return null;
}

/** The report without its trailing `## Sources` list (the page renders its own). */
export function stripSourcesSection(markdown: string): string {
  const lines = markdown.split(/\r?\n/);
  const section = findSourcesSection(lines);
  if (!section) return markdown;
  return [...lines.slice(0, section.start), ...lines.slice(section.end)].join('\n').trimEnd();
}

export interface ParsedSource {
  number: number;
  title: string;
  url: string;
}

const SOURCE_LINE = /^\s*[-*]\s*\[(\d{1,5})\]\s+(.+?)\s+(?:—|–|-)\s+(https?:\/\/\S+)\s*$/;

/**
 * Read the `## Sources` list out of the report text. Only a fallback: the
 * response task normally carries the same list as structured data.
 */
export function parseSourcesSection(markdown: string): ParsedSource[] {
  const lines = markdown.split(/\r?\n/);
  const section = findSourcesSection(lines);
  if (!section) return [];
  const out: ParsedSource[] = [];
  for (const line of lines.slice(section.start + 1, section.end)) {
    const match = SOURCE_LINE.exec(line);
    if (match) out.push({ number: Number(match[1]), title: match[2], url: match[3] });
  }
  return out;
}
