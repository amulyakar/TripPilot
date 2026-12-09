import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

import {
  CITE_PREFIX,
  citationNumbers,
  parseSourcesSection,
  remarkCitations,
  stripSourcesSection,
} from './citations';

function render(markdown: string, known: number[]): string {
  return renderToStaticMarkup(
    <ReactMarkdown
      remarkPlugins={[remarkGfm, remarkCitations(new Set(known))]}
      urlTransform={(url) => url}
    >
      {markdown}
    </ReactMarkdown>,
  );
}

describe('remarkCitations', () => {
  it('turns a known [201] into a citation link', () => {
    const html = render('INR 9,765 per person [201].', [201]);
    expect(html).toContain(`href="${CITE_PREFIX}201"`);
    expect(html).toContain('>201<');
  });

  it('leaves an unknown number as plain text', () => {
    const html = render('A claim [999].', [201]);
    expect(html).toContain('[999]');
    expect(html).not.toContain(CITE_PREFIX);
  });

  it('handles several numbers in one bracket', () => {
    const html = render('Both [201, 202] agree.', [201, 202]);
    expect(html).toContain(`${CITE_PREFIX}201`);
    expect(html).toContain(`${CITE_PREFIX}202`);
  });

  it('does not touch code, inline code or existing links', () => {
    const html = render('Use `[201]` here, see [the page](https://example.com/[201]) too.\n\n```\n[201]\n```', [201]);
    expect(html).not.toContain(CITE_PREFIX);
  });

  it('works inside list items and table cells', () => {
    const html = render('- item [201]\n\n| a | b |\n| - | - |\n| x [202] | y |', [201, 202]);
    expect(html).toContain(`${CITE_PREFIX}201`);
    expect(html).toContain(`${CITE_PREFIX}202`);
  });

  it('leaves unrelated brackets alone', () => {
    const html = render('An array [a, b] and [1] and [x](https://example.com).', []);
    expect(html).not.toContain(CITE_PREFIX);
  });
});

describe('citationNumbers', () => {
  it('lists each number once, in order of first use', () => {
    expect(citationNumbers('a [202] b [201, 202] c [301]')).toEqual([202, 201, 301]);
  });
});

const REPORT = [
  '# Trip',
  '',
  'Body [201].',
  '',
  '## Sources',
  '- [201] Google Flights: DEL to GOI on 2026-12-20 — https://www.google.com/travel/flights?q=1',
  '- [301] Map: Baga Beachway, GuestHouse — https://www.google.com/maps/search/?api=1&query=Baga',
  '',
  '## Appendix',
  'Kept.',
].join('\n');

describe('the Sources section', () => {
  it('is stripped from the rendered report, leaving what follows it', () => {
    const stripped = stripSourcesSection(REPORT);
    expect(stripped).not.toContain('## Sources');
    expect(stripped).not.toContain('Google Flights');
    expect(stripped).toContain('Body [201].');
    expect(stripped).toContain('## Appendix');
  });

  it('is returned unchanged when there is none', () => {
    expect(stripSourcesSection('# Hi\n\ntext')).toBe('# Hi\n\ntext');
  });

  it('is parsed into numbered sources as a fallback', () => {
    expect(parseSourcesSection(REPORT)).toEqual([
      { number: 201, title: 'Google Flights: DEL to GOI on 2026-12-20', url: 'https://www.google.com/travel/flights?q=1' },
      { number: 301, title: 'Map: Baga Beachway, GuestHouse', url: 'https://www.google.com/maps/search/?api=1&query=Baga' },
    ]);
  });

  it('ignores a "Sources" heading inside a code fence', () => {
    const fenced = '```\n## Sources\n```\n\ntext';
    expect(stripSourcesSection(fenced)).toBe(fenced);
  });
});
