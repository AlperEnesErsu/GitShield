import type { ReactNode } from "react";

/* The parts of Markdown that issues use most, turned into React elements. Raw HTML in the text
   stays text: issue bodies are written by anyone, and this page can act on the user's GitHub. */

const INLINE = /`([^`\n]+)`|\*\*([^*\n]+)\*\*|\*([^*\s][^*\n]*)\*|!?\[([^\]\n]*)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>)]+)/g;

function inline(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  let at = 0;
  for (const m of text.matchAll(INLINE)) {
    if (m.index > at) out.push(text.slice(at, m.index));
    const [whole, code, bold, italic, label, href, url] = m;
    if (code !== undefined) out.push(<code key={m.index}>{code}</code>);
    else if (bold !== undefined) out.push(<strong key={m.index}>{inline(bold)}</strong>);
    else if (italic !== undefined) out.push(<em key={m.index}>{inline(italic)}</em>);
    else out.push(<a key={m.index} href={href ?? url} target="_blank" rel="noreferrer">{label || (href ?? url)}</a>);
    at = m.index + whole.length;
  }
  if (at < text.length) out.push(text.slice(at));
  return out;
}

const HEADING = /^#{1,6}\s+(.*)$/;
const ITEM = /^(\s*)(?:[-*+]|(\d+)[.)])\s+(?:\[([ xX])\]\s+)?(.*)$/;
const QUOTE = /^>\s?/;
const FENCE = /^\s*(```|~~~)/;
const starts = (line: string) => HEADING.test(line) || ITEM.test(line) || QUOTE.test(line) || FENCE.test(line);

export function Markdown({ text }: { text: string }) {
  const lines = text.replace(/\r\n/g, "\n").replace(/<!--[\s\S]*?-->/g, "").split("\n");
  const blocks: ReactNode[] = [];
  let i = 0;
  while (i < lines.length) {
    const key = i;
    const line = lines[i];
    const heading = HEADING.exec(line);
    if (!line.trim()) {
      i++;
    } else if (FENCE.test(line)) {
      const body: string[] = [];
      for (i++; i < lines.length && !FENCE.test(lines[i]); i++) body.push(lines[i]);
      i++;
      blocks.push(<pre key={key}>{body.join("\n")}</pre>);
    } else if (heading) {
      blocks.push(<h4 key={key}>{inline(heading[1])}</h4>);
      i++;
    } else if (ITEM.test(line)) {
      const items: ReactNode[] = [];
      for (let m = ITEM.exec(line); m; m = i < lines.length ? ITEM.exec(lines[i]) : null) {
        const [, indent, number, box, first] = m;
        const at = i++;
        let body = first;
        // An indented line below an item continues it.
        while (i < lines.length && /^\s+\S/.test(lines[i]) && !starts(lines[i])) body += ` ${lines[i++].trim()}`;
        const mark = box !== undefined ? (box === " " ? "☐" : "☑") : number ? `${number}.` : "•";
        items.push(
          <li key={at} style={{ paddingLeft: Math.min(indent.length, 8) * 7 }}>
            <span className="md-mark">{mark}</span><span>{inline(body)}</span>
          </li>,
        );
      }
      blocks.push(<ul key={key}>{items}</ul>);
    } else if (QUOTE.test(line)) {
      const body: string[] = [];
      for (; i < lines.length && QUOTE.test(lines[i]); i++) body.push(lines[i].replace(QUOTE, ""));
      blocks.push(<blockquote key={key}>{inline(body.join("\n"))}</blockquote>);
    } else {
      const body = [line];
      for (i++; i < lines.length && lines[i].trim() && !starts(lines[i]); i++) body.push(lines[i]);
      blocks.push(<p key={key}>{inline(body.join("\n"))}</p>);
    }
  }
  return <div className="md">{blocks}</div>;
}
