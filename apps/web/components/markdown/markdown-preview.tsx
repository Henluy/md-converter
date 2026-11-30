'use client';

import 'highlight.js/styles/github.css';

import { Check, Copy, Download } from 'lucide-react';
import { useState } from 'react';
import ReactMarkdown, { defaultUrlTransform } from 'react-markdown';
import rehypeHighlight from 'rehype-highlight';
import remarkGfm from 'remark-gfm';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { fileMediaUrl } from '@/lib/api-client';
import { cn } from '@/lib/utils';

export interface MarkdownPreviewProps {
  content: string;
  /** Converted file id: lets relative image paths load from the API. */
  fileId?: string;
  /** When present, renders a floating "Télécharger" CTA in the bottom-right. */
  downloadUrl?: string;
  className?: string;
}

// Images extracted by the converter are referenced as ``<stem>_media/<name>``,
// relative to the .md file. In the browser that path resolved against the
// page URL (/jobs/<id>) and every image was broken.
const RELATIVE_MEDIA = /^(?:\.\/)?[^/:?#]+_media\/([^/?#]+)$/;

function mediaUrlTransform(fileId: string | undefined) {
  return (url: string, key: string): string => {
    const safe = defaultUrlTransform(url);
    if (!fileId || key !== 'src') return safe;
    const match = RELATIVE_MEDIA.exec(url) ?? /^(?:\.\/)?media\/([^/?#]+)$/.exec(url);
    return match?.[1] ? fileMediaUrl(fileId, match[1]) : safe;
  };
}

export function MarkdownPreview({
  content,
  fileId,
  downloadUrl,
  className,
}: MarkdownPreviewProps) {
  const [copied, setCopied] = useState(false);

  const onCopy = async () => {
    try {
      await navigator.clipboard.writeText(content);
      setCopied(true);
      toast.success('Markdown copié');
      setTimeout(() => setCopied(false), 1800);
    } catch {
      toast.error('Impossible de copier');
    }
  };

  return (
    <section className={cn('relative', className)}>
      <div className="absolute right-3 top-3 z-10">
        <Button
          variant="outline"
          size="sm"
          onClick={onCopy}
          aria-label="Copier le markdown"
        >
          {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
          {copied ? 'Copié' : 'Copier'}
        </Button>
      </div>

      <article
        className={cn(
          'prose-editorial rounded-[var(--radius-md)] border border-[var(--border)]',
          'bg-[var(--card)] p-8 md:p-12',
        )}
      >
        <ReactMarkdown
          remarkPlugins={[remarkGfm]}
          rehypePlugins={[rehypeHighlight]}
          urlTransform={mediaUrlTransform(fileId)}
        >
          {content}
        </ReactMarkdown>
      </article>

      {downloadUrl && (
        <a
          href={downloadUrl}
          download
          className={cn(
            'fixed bottom-6 right-6 z-20 inline-flex items-center gap-2 rounded-full',
            'bg-[var(--accent)] px-5 py-3 text-sm font-medium text-[var(--accent-foreground)]',
            'shadow-[0_2px_12px_color-mix(in_oklch,var(--accent)_30%,transparent)]',
            'transition-transform hover:scale-[1.02] active:scale-[0.98]',
            'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ring)] focus-visible:ring-offset-2',
          )}
          aria-label="Télécharger le markdown"
        >
          <Download className="h-4 w-4" />
          Télécharger
        </a>
      )}
    </section>
  );
}
