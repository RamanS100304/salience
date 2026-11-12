import { cn } from '@/lib/utils';
import type { SnippetPart } from '@/types/api';

/**
 * The text around what a search found, the matches marked.
 *
 * The parts are plain text from the API; React escapes them, so a message that
 * contains `<b>` shows `<b>`. A match is a `<mark>`, which a screen reader
 * announces as highlighted, and which carries a background as well as weight,
 * so it does not depend on colour alone.
 */
export function Snippet({
  parts,
  className,
}: {
  parts: readonly SnippetPart[];
  className?: string;
}) {
  return (
    <p
      className={cn(
        'text-foreground/90 whitespace-pre-line break-words text-sm leading-relaxed',
        className,
      )}
    >
      {parts.map((part, index) =>
        part.match ? (
          <mark
            key={index}
            className="bg-primary/25 text-foreground rounded-sm px-0.5 font-semibold"
          >
            {part.text}
          </mark>
        ) : (
          <span key={index}>{part.text}</span>
        ),
      )}
    </p>
  );
}
