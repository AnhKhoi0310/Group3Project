import { useId, useState, type FormEvent, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError, type ApiClient } from "../api/client";
import { exportAnalysisMarkdown } from "../api/exports";
import { copyTarget, deleteTarget, type AnalysisTarget } from "../api/targets";
import Button from "./Button";

const MAX_NAME_LENGTH = 255;
const NAME_REQUIRED = "Enter a name for this analysis.";
const UNEXPECTED = "Something went wrong on our side. Please try again.";

function filenameSlug(name: string, targetId: number): string {
  const slug = name
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
  return slug || `analysis-${targetId}`;
}

function Dialog({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const titleId = useId();
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
      onClick={onClose}
      onKeyDown={(event) => event.key === "Escape" && onClose()}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="w-full max-w-md space-y-4 rounded-lg bg-white p-6 shadow-xl"
        onClick={(event) => event.stopPropagation()}
      >
        <h2 id={titleId} className="text-lg font-semibold">
          {title}
        </h2>
        {children}
      </div>
    </div>
  );
}

function SaveAsDialog({
  api,
  target,
  onClose,
}: {
  api: ApiClient;
  target: AnalysisTarget;
  onClose: () => void;
}) {
  const navigate = useNavigate();
  const inputId = useId();
  const [name, setName] = useState(`${target.name} (copy)`.slice(0, 255));
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      setError(NAME_REQUIRED);
      return;
    }
    setSaving(true);
    setError("");
    try {
      const copy = await copyTarget(api, target.id, trimmed);
      navigate(`/targets/${copy.id}`, {
        state: { copiedFrom: target.name },
      });
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? (caught.fieldErrors.name ?? caught.message)
          : UNEXPECTED,
      );
      setSaving(false);
    }
  }

  return (
    <Dialog title="Save as a new analysis" onClose={onClose}>
      <p className="text-sm text-slate-600">
        Creates a separate analysis with the same source and the current{" "}
        reviews. Questions asked here are not copied. Later changes to either
        one don't affect the other.
      </p>
      <form onSubmit={submit} noValidate className="space-y-3">
        <div>
          <label htmlFor={inputId} className="block text-sm font-medium">
            Name for the new analysis
          </label>
          <input
            id={inputId}
            autoFocus
            value={name}
            maxLength={MAX_NAME_LENGTH}
            onChange={(event) => setName(event.target.value)}
            aria-invalid={error ? true : undefined}
            className={`mt-1 w-full rounded-md border bg-white px-3 py-2 ${
              error ? "border-red-500" : "border-slate-300"
            }`}
          />
          {error && (
            <p role="alert" className="mt-1 text-sm text-red-700">
              {error}
            </p>
          )}
        </div>
        <div className="flex justify-end gap-2">
          <Button
            type="button"
            variant="secondary"
            onClick={onClose}
            disabled={saving}
          >
            Cancel
          </Button>
          <Button type="submit" disabled={saving}>
            {saving ? "Saving…" : "Save as new analysis"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function DeleteDialog({
  api,
  target,
  onClose,
}: {
  api: ApiClient;
  target: AnalysisTarget;
  onClose: () => void;
}) {
  const navigate = useNavigate();
  const inputId = useId();
  const [typed, setTyped] = useState("");
  const [error, setError] = useState("");
  const [deleting, setDeleting] = useState(false);
  const confirmed = typed.trim() === target.name;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!confirmed) return;
    setDeleting(true);
    setError("");
    try {
      await deleteTarget(api, target.id);
      navigate("/targets", { state: { deletedName: target.name } });
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : UNEXPECTED);
      setDeleting(false);
    }
  }

  return (
    <Dialog title="Delete this analysis?" onClose={onClose}>
      <p className="text-sm text-slate-700">
        This permanently deletes <strong>{target.name}</strong>, its saved
        reviews and its collection history. It can't be undone.
      </p>
      <form onSubmit={submit} noValidate className="space-y-3">
        <div>
          <label htmlFor={inputId} className="block text-sm font-medium">
            Type the analysis name to confirm
          </label>
          <input
            id={inputId}
            autoFocus
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
            placeholder={target.name}
            className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2"
          />
        </div>
        {error && (
          <p role="alert" className="text-sm text-red-700">
            {error}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button
            type="button"
            variant="secondary"
            onClick={onClose}
            disabled={deleting}
          >
            Cancel
          </Button>
          <button
            type="submit"
            disabled={!confirmed || deleting}
            className="rounded-md bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-50"
          >
            {deleting ? "Deleting…" : "Delete analysis"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}

/** Save As, Markdown export, and Delete for the open analysis. */
export default function AnalysisActions({
  api,
  target,
}: {
  api: ApiClient;
  target: AnalysisTarget;
}) {
  const [open, setOpen] = useState<"save-as" | "delete" | null>(null);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState("");
  const close = () => setOpen(null);

  async function downloadMarkdown() {
    if (exporting) return;
    setExporting(true);
    setExportError("");
    try {
      const blob = await exportAnalysisMarkdown(api, target.id);
      const objectUrl = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = objectUrl;
      anchor.download = `${filenameSlug(target.name, target.id)}-analysis.md`;
      anchor.style.display = "none";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } catch (caught) {
      setExportError(caught instanceof ApiError ? caught.message : UNEXPECTED);
    } finally {
      setExporting(false);
    }
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" onClick={() => setOpen("save-as")}>
          Save as…
        </Button>
        <Button
          variant="secondary"
          onClick={() => void downloadMarkdown()}
          disabled={exporting}
        >
          {exporting ? "Preparing Markdown…" : "Download Markdown"}
        </Button>
        <button
          type="button"
          onClick={() => setOpen("delete")}
          className="rounded-md border border-red-300 bg-white px-4 py-2 text-sm font-medium text-red-700 transition-colors hover:bg-red-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-red-500 disabled:opacity-50 dark:border-red-900 dark:bg-slate-800 dark:text-red-300 dark:hover:bg-red-950/60"
        >
          Delete analysis
        </button>
      </div>
      {exportError && (
        <p role="alert" className="text-sm text-red-700">
          {exportError}
        </p>
      )}
      {open === "save-as" && (
        <SaveAsDialog api={api} target={target} onClose={close} />
      )}
      {open === "delete" && (
        <DeleteDialog api={api} target={target} onClose={close} />
      )}
    </div>
  );
}
