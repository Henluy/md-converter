'use client';

import {
  AlertTriangle,
  BookOpen,
  ChevronRight,
  Download,
  FileDown,
  FileText,
  Loader2,
} from 'lucide-react';
import Link from 'next/link';
import { useParams, useRouter } from 'next/navigation';
import { useState } from 'react';

import { DeleteJobDialog } from '@/components/jobs/delete-job-dialog';
import { MarkdownPreview } from '@/components/markdown/markdown-preview';
import { ThemeToggle } from '@/components/theme-toggle';
import { Badge } from '@/components/ui/badge';
import {
  fileDownloadUrl,
  jobDownloadUrl,
  type FileRead,
  type JobStatus,
  type QualityLevel,
  type TargetFormat,
} from '@/lib/api-client';
import { useFileBlobUrl } from '@/lib/hooks/use-file-blob';
import { useFileContent } from '@/lib/hooks/use-file-content';
import { useJob } from '@/lib/hooks/use-job';
import { formatBytes } from '@/lib/format';
import { JOB_STATUS_COPY, QUALITY_COPY } from '@/lib/quality';
import { cn } from '@/lib/utils';

const QUALITY_DOT: Record<QualityLevel, string> = {
  high: 'var(--success)',
  medium: 'var(--accent)',
  low: 'var(--destructive)',
};

export default function JobDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const jobId = params.id;
  const job = useJob(jobId);

  const doneFiles = (job.data?.files ?? []).filter((f) => f.output_path);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const activeId = selectedId ?? doneFiles[0]?.id ?? null;
  const activeFile = job.data?.files.find((f) => f.id === activeId) ?? null;
  const titleFile = job.data?.files[0];

  return (
    <main className="mx-auto flex min-h-dvh max-w-7xl flex-col px-6 py-8 md:px-10">
      <header className="flex items-center justify-between border-b border-[var(--border)] pb-6">
        <Link
          href="/"
          className="flex items-center gap-3 transition-opacity hover:opacity-80"
        >
          <span
            aria-hidden
            className="grid h-9 w-9 place-items-center rounded-[var(--radius-md)] bg-[var(--accent)] text-[var(--accent-foreground)]"
          >
            <BookOpen className="h-5 w-5" />
          </span>
          <div>
            <p className="font-display text-lg leading-none">md-converter</p>
            <p className="text-xs text-[var(--muted-foreground)]">
              Retour au tableau de bord
            </p>
          </div>
        </Link>
        <ThemeToggle />
      </header>

      <div className="mt-6 mb-4 flex items-center justify-between">
        <nav
          aria-label="Fil d'Ariane"
          className="flex min-w-0 items-center gap-1.5 text-xs text-[var(--muted-foreground)]"
        >
          <Link
            href="/"
            className="shrink-0 transition-colors hover:text-[var(--foreground)]"
          >
            Accueil
          </Link>
          <ChevronRight className="h-3 w-3 shrink-0 opacity-50" aria-hidden />
          <Link
            href="/history"
            className="shrink-0 transition-colors hover:text-[var(--foreground)]"
          >
            Jobs
          </Link>
          <ChevronRight className="h-3 w-3 shrink-0 opacity-50" aria-hidden />
          <span className="truncate text-[var(--foreground)]" aria-current="page">
            {titleFile?.original_filename ?? '…'}
          </span>
        </nav>
        {job.data && (
          <DeleteJobDialog
            jobId={job.data.id}
            jobLabel={titleFile?.original_filename ?? job.data.id}
            onDeleted={() => router.push('/')}
          />
        )}
      </div>

      {job.isError && (
        <ErrorState detail={job.error?.detail ?? 'Erreur inconnue'} />
      )}

      {!job.isError && job.isLoading && <LoadingState />}

      {job.data && (
        <div className="grid flex-1 grid-cols-1 gap-8 lg:grid-cols-[280px_1fr]">
          <aside className="space-y-4">
            <section className="rounded-[var(--radius-md)] border border-[var(--border)] bg-[var(--card)] p-5">
              <div className="mb-4 flex items-center justify-between">
                <span className="text-[10px] uppercase tracking-widest text-[var(--muted-foreground)]/70">
                  Statut
                </span>
                <Badge variant={JOB_STATUS_COPY[job.data.status].variant}>
                  {JOB_STATUS_COPY[job.data.status].label}
                </Badge>
              </div>
              <dl className="space-y-2 text-xs">
                <Row label="Fichiers" value={`${job.data.processed_files}/${job.data.total_files}`} />
                <Row
                  label="Créé"
                  value={
                    job.data.created_at
                      ? new Date(job.data.created_at).toLocaleString('fr-FR')
                      : '—'
                  }
                />
                <Row
                  label="Terminé"
                  value={
                    job.data.completed_at
                      ? new Date(job.data.completed_at).toLocaleString('fr-FR')
                      : '—'
                  }
                />
              </dl>
              {job.data.error_message && (
                <p className="mt-4 rounded-[var(--radius-sm)] bg-[color-mix(in_oklch,var(--destructive)_10%,transparent)] px-3 py-2 text-xs text-[var(--destructive)]">
                  {job.data.error_message}
                </p>
              )}
              {doneFiles.length > 1 &&
                (job.data.status === 'done' ||
                  job.data.status === 'partial_success') && (
                  <a
                    href={jobDownloadUrl(job.data.id)}
                    download
                    className="mt-4 inline-flex w-full items-center justify-center gap-2 rounded-[var(--radius-md)] border border-[var(--border)] px-4 py-2 text-xs font-medium transition-colors hover:bg-[var(--muted)]"
                  >
                    <Download className="h-3.5 w-3.5" />
                    Télécharger tout (.zip)
                  </a>
                )}
            </section>

            <FileList
              files={job.data.files}
              activeId={activeId}
              onSelect={setSelectedId}
            />
          </aside>

          <article className="space-y-4">
            {activeFile && <QualityPanel file={activeFile} />}
            {activeId && activeFile ? (
              job.data.target_format === 'markdown' ? (
                <FilePreview fileId={activeId} />
              ) : (
                <ExportPreview
                  file={activeFile}
                  target={job.data.target_format}
                />
              )
            ) : (
              <PreviewEmpty
                status={job.data.status}
                target={job.data.target_format}
              />
            )}
          </article>
        </div>
      )}
    </main>
  );
}

function QualityPanel({ file }: { file: FileRead }) {
  const quality = file.quality_level ? QUALITY_COPY[file.quality_level] : null;
  const warnings = file.warnings ?? [];
  if (!quality && warnings.length === 0) return null;

  return (
    <section className="rounded-[var(--radius-md)] border border-[var(--border)] bg-[var(--card)] p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[10px] uppercase tracking-widest text-[var(--muted-foreground)]/70">
          Qualité
        </span>
        {quality && <Badge variant={quality.variant}>{quality.label}</Badge>}
        {file.quality_score != null && (
          <span className="font-mono text-[10px] text-[var(--muted-foreground)]">
            {Math.round(file.quality_score * 100)}/100
          </span>
        )}
      </div>
      {warnings.length > 0 && (
        <ul className="mt-3 space-y-1.5">
          {warnings.map((warning, i) => (
            <li
              key={i}
              className="flex items-start gap-2 text-xs text-[var(--muted-foreground)]"
            >
              <AlertTriangle
                className="mt-0.5 h-3 w-3 shrink-0 text-[var(--accent)]"
                aria-hidden
              />
              <span>{warning}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function FilePreview({ fileId }: { fileId: string }) {
  const content = useFileContent(fileId);
  if (content.isLoading) return <PreviewSkeleton />;
  if (content.isError) {
    return (
      <ErrorState
        detail={content.error?.detail ?? 'Lecture du markdown impossible.'}
      />
    );
  }
  return (
    <MarkdownPreview
      content={content.data ?? ''}
      fileId={fileId}
      downloadUrl={fileDownloadUrl(fileId)}
    />
  );
}

function ExportPreview({
  file,
  target,
}: {
  file: FileRead;
  target: TargetFormat;
}) {
  // Exported documents are binary — no inline markdown. Offer a clear
  // download card, plus a native inline preview for PDF.
  const stem = file.original_filename.replace(/\.[^.]+$/, '');
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-4 rounded-[var(--radius-md)] border border-[var(--border)] bg-[var(--card)] p-5">
        <span
          aria-hidden
          className="grid h-12 w-12 shrink-0 place-items-center rounded-[var(--radius-md)] bg-[color-mix(in_oklch,var(--accent)_12%,transparent)] text-[var(--accent)]"
        >
          <FileDown className="h-6 w-6" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="font-display truncate">
            {stem}.{target}
          </p>
          <p className="text-xs text-[var(--muted-foreground)]">
            {target.toUpperCase()}
            {file.size_bytes ? ` · ${formatBytes(file.size_bytes)}` : ''}
          </p>
        </div>
        <a
          href={fileDownloadUrl(file.id)}
          download
          className="inline-flex items-center gap-2 rounded-[var(--radius-md)] bg-[var(--accent)] px-4 py-2 text-sm font-medium text-[var(--accent-foreground)] transition-opacity hover:opacity-90"
        >
          <Download className="h-4 w-4" />
          Télécharger
        </a>
      </div>
      {target === 'pdf' && <PdfPreview fileId={file.id} />}
    </div>
  );
}

function PdfPreview({ fileId }: { fileId: string }) {
  const { url, isError } = useFileBlobUrl(fileId, true);
  if (isError) return null; // The download card above is still available.
  if (!url) return <PreviewSkeleton />;
  return (
    <iframe
      title="Aperçu PDF"
      src={url}
      className="h-[75vh] w-full rounded-[var(--radius-md)] border border-[var(--border)] bg-[var(--card)]"
    />
  );
}

function FileList({
  files,
  activeId,
  onSelect,
}: {
  files: FileRead[];
  activeId: string | null;
  onSelect: (id: string) => void;
}) {
  if (files.length === 0) return null;
  return (
    <section>
      <h2 className="font-display mb-3 text-sm tracking-tight text-[var(--muted-foreground)]">
        Fichiers
      </h2>
      <ul className="space-y-1.5">
        {files.map((file) => {
          const isActive = file.id === activeId;
          const ready = file.status === 'done';
          const failed = file.status === 'failed';
          return (
            <li key={file.id}>
              <button
                onClick={() => ready && onSelect(file.id)}
                disabled={!ready}
                title={failed ? (file.error_message ?? undefined) : undefined}
                className={cn(
                  'flex w-full items-center gap-2.5 rounded-[var(--radius-sm)] px-2.5 py-2 text-left text-xs transition-colors',
                  isActive && 'bg-[var(--muted)]',
                  ready
                    ? 'hover:bg-[var(--muted)]'
                    : 'cursor-not-allowed opacity-50',
                )}
              >
                {failed ? (
                  <AlertTriangle
                    className="h-3.5 w-3.5 shrink-0 text-[var(--destructive)]"
                    aria-hidden
                  />
                ) : (
                  <FileText className="h-3.5 w-3.5 shrink-0" aria-hidden />
                )}
                <span className="min-w-0 flex-1 truncate">
                  {file.original_filename}
                </span>
                {ready && file.quality_level && (
                  <span
                    aria-hidden
                    title={QUALITY_COPY[file.quality_level].label}
                    className="h-2 w-2 shrink-0 rounded-full"
                    style={{ backgroundColor: QUALITY_DOT[file.quality_level] }}
                  />
                )}
                {file.size_bytes && (
                  <span className="font-mono shrink-0 text-[10px] text-[var(--muted-foreground)]">
                    {formatBytes(file.size_bytes)}
                  </span>
                )}
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt className="shrink-0 text-[var(--muted-foreground)]">{label}</dt>
      <dd className="truncate text-right">{value}</dd>
    </div>
  );
}

function LoadingState() {
  return (
    <div className="grid flex-1 place-items-center py-32 text-[var(--muted-foreground)]">
      <Loader2 className="h-6 w-6 animate-spin" />
      <p className="mt-3 text-xs">Chargement…</p>
    </div>
  );
}

function PreviewSkeleton() {
  return (
    <div className="space-y-3 rounded-[var(--radius-md)] border border-[var(--border)] bg-[var(--card)] p-8">
      {[...Array(8)].map((_, i) => (
        <div
          key={i}
          className="h-3 animate-pulse rounded-[var(--radius-sm)] bg-[var(--muted)]"
          style={{ width: `${60 + ((i * 13) % 35)}%` }}
        />
      ))}
    </div>
  );
}

function PreviewEmpty({
  status,
  target,
}: {
  status: JobStatus;
  target: TargetFormat;
}) {
  const idle =
    target === 'markdown'
      ? 'Pas de fichier à prévisualiser.'
      : 'Pas de fichier à télécharger.';
  const copy =
    status === 'pending'
      ? 'En file d’attente.'
      : status === 'processing'
      ? 'Conversion en cours, le résultat apparaîtra ici.'
      : status === 'failed'
      ? 'Aucun fichier n’a pu être converti.'
      : idle;
  return (
    <div className="grid place-items-center rounded-[var(--radius-md)] border border-dashed border-[var(--border)] bg-[var(--card)] px-6 py-24 text-center">
      <Loader2
        className={cn('h-6 w-6 text-[var(--muted-foreground)]/60', status === 'processing' && 'animate-spin')}
      />
      <p className="font-display mt-4">{copy}</p>
    </div>
  );
}

function ErrorState({ detail }: { detail: string }) {
  return (
    <div className="rounded-[var(--radius-md)] border border-[var(--destructive)] bg-[color-mix(in_oklch,var(--destructive)_5%,var(--card))] p-6">
      <h3 className="font-display text-lg text-[var(--destructive)]">
        Quelque chose s’est mal passé
      </h3>
      <p className="mt-2 text-sm text-[var(--muted-foreground)]">{detail}</p>
      <Link
        href="/"
        className="mt-4 inline-flex h-10 items-center justify-center rounded-[var(--radius-md)] bg-[var(--accent)] px-4 text-sm font-medium text-[var(--accent-foreground)] hover:opacity-90"
      >
        Retour
      </Link>
    </div>
  );
}
