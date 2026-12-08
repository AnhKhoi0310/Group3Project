import { useId, useState, type FormEvent, type KeyboardEvent } from "react";
import { ApiError, type ApiClient } from "../api/client";
import { renameTarget, type AnalysisTarget } from "../api/targets";
import Button from "./Button";

const MAX_NAME_LENGTH = 255;
const NAME_REQUIRED = "Enter a name for this analysis.";
const UNEXPECTED = "We couldn't rename this analysis. Please try again.";

interface Props {
  api: ApiClient;
  target: AnalysisTarget;
  /** Called with the saved target after a successful rename. */
  onRenamed: (target: AnalysisTarget) => void;
}

/**
 * The analysis name as the page heading, with an inline Rename action
 * (S3-002). Only the display name changes; the source and reviews stay.
 */
export default function AnalysisName({ api, target, onRenamed }: Props) {
  const inputId = useId();
  const errorId = `${inputId}-error`;
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(target.name);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  function start() {
    setDraft(target.name);
    setError("");
    setEditing(true);
  }

  function cancel() {
    setEditing(false);
    setError("");
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    const name = draft.trim();
    if (!name) {
      setError(NAME_REQUIRED);
      return;
    }
    if (name === target.name) {
      cancel();
      return;
    }
    setSaving(true);
    setError("");
    try {
      onRenamed(await renameTarget(api, target.id, name));
      setEditing(false);
    } catch (caught) {
      if (caught instanceof ApiError) {
        setError(caught.fieldErrors.name ?? caught.message);
      } else {
        setError(UNEXPECTED);
      }
    } finally {
      setSaving(false);
    }
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Escape") cancel();
  }

  if (!editing) {
    return (
      <div className="mt-2 flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold">{target.name}</h1>
        <button
          type="button"
          onClick={start}
          className="rounded-md px-2 py-1 text-sm font-medium text-indigo-700 hover:bg-indigo-50 dark:text-indigo-300 dark:hover:bg-slate-800"
        >
          Rename
        </button>
      </div>
    );
  }

  return (
    <form onSubmit={save} noValidate className="mt-2 space-y-1">
      <h1 className="sr-only">{target.name}</h1>
      <label htmlFor={inputId} className="block text-sm font-medium">
        Analysis name
      </label>
      <div className="flex flex-wrap items-center gap-2">
        <input
          id={inputId}
          autoFocus
          value={draft}
          maxLength={MAX_NAME_LENGTH}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={onKeyDown}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorId : undefined}
          className={`min-w-0 flex-1 rounded-md border bg-white px-3 py-2 text-lg font-semibold text-slate-900 dark:bg-slate-800 dark:text-slate-100 ${
            error ? "border-red-500" : "border-slate-300 dark:border-slate-600"
          }`}
        />
        <Button type="submit" disabled={saving}>
          {saving ? "Saving…" : "Save name"}
        </Button>
        <Button
          type="button"
          variant="secondary"
          onClick={cancel}
          disabled={saving}
        >
          Cancel
        </Button>
      </div>
      {error && (
        <p id={errorId} role="alert" className="text-sm text-red-700">
          {error}
        </p>
      )}
      <p className="text-xs text-slate-500 dark:text-slate-400">
        Renaming changes only the name. The source and reviews stay the same.
      </p>
    </form>
  );
}
