import { useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ChevronRight, Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Notice } from "@/components/ui/notice";
import { paginate, Pagination } from "@/components/ui/pagination";
import { EmptyState } from "@/components/shell/EmptyState";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogBody,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { useApi, useSession } from "@/lib/session";
import { useAsync } from "@/lib/useAsync";
import { hasRole } from "@/lib/capabilities";
import { ApiError, type StudySummary } from "@/lib/api";
import { NAME_MAX_LENGTH } from "@/lib/uiText";
import { browserNameStore, rememberStudyName, studyDisplayName } from "@/lib/studyNames";
import { studyContainer } from "@/lib/studyContainer";

const STUDIES_PER_PAGE = 12;

export function Studies() {
  const api = useApi();
  const { me, loading: meLoading, refresh } = useSession();
  const navigate = useNavigate();
  const { data, loading, error, reload, setData } = useAsync(() => api.listStudies(), [api]);
  const [composing, setComposing] = useState(false);
  const [name, setName] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<StudySummary | null>(null);
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const nameRef = useRef<HTMLInputElement>(null);
  const names = browserNameStore();

  const studies = useMemo(
    () =>
      (data ?? [])
        .map((study) => ({ study, title: studyDisplayName(names, study.id, study.name) }))
        .sort((a, b) => a.title.localeCompare(b.title)),
    [data, names],
  );
  const query = search.trim().toLocaleLowerCase();
  const results = paginate(
    query ? studies.filter(({ title }) => title.toLocaleLowerCase().includes(query)) : studies,
    page,
    STUDIES_PER_PAGE,
  );

  const startCreating = () => {
    setCreateError("");
    setComposing(true);
    requestAnimationFrame(() => nameRef.current?.focus());
  };

  const create = async () => {
    const title = name.trim();
    if (!title || creating || meLoading) return;
    setCreating(true);
    setCreateError("");
    try {
      const slug = await studyContainer(api, me, refresh);
      const study = await api.createStudy(slug, title);
      rememberStudyName(names, study.id, title);
      await refresh();
      navigate(`/studies/${encodeURIComponent(study.id)}`);
    } catch (e) {
      setCreateError(
        e instanceof ApiError && e.fromServer
          ? e.message
          : "Could not create the study. Try again in a moment.",
      );
    } finally {
      setCreating(false);
    }
  };

  const remove = async () => {
    if (!deleteTarget || deleting) return;
    setDeleting(true);
    setDeleteError("");
    try {
      await api.deleteStudy(deleteTarget.id);
      setData((current) => current?.filter((study) => study.id !== deleteTarget.id) ?? null);
      setDeleteTarget(null);
      reload();
    } catch (e) {
      setDeleteError(e instanceof ApiError ? e.message : "Could not delete this study.");
    } finally {
      setDeleting(false);
    }
  };

  const changeDeleteOpen = (open: boolean) => {
    if (deleting) return;
    if (!open) {
      setDeleteTarget(null);
      setDeleteError("");
    }
  };

  const deleteName = deleteTarget
    ? studyDisplayName(names, deleteTarget.id, deleteTarget.name)
    : "";

  return (
    <div className="mx-auto flex max-w-reading flex-col gap-section p-gutter">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="type-title text-text">Studies</h1>
        {studies.length > 0 && !composing && (
          <Button onClick={startCreating}>
            <Plus aria-hidden /> New study
          </Button>
        )}
      </header>

      {composing && (
        <form
          className="flex flex-col gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            void create();
          }}
        >
          <label className="type-label font-medium text-text" htmlFor="new-study-name">
            Study name
          </label>
          <div className="flex flex-wrap gap-2">
            <Input
              ref={nameRef}
              id="new-study-name"
              autoFocus
              placeholder="e.g. AI assistance and debugging"
              value={name}
              onChange={(event) => setName(event.target.value)}
              maxLength={NAME_MAX_LENGTH}
              disabled={creating || meLoading}
            />
            <Button type="submit" disabled={!name.trim() || creating || meLoading}>
              {creating ? "Creating…" : "Create study"}
            </Button>
            <Button
              type="button"
              variant="ghost"
              disabled={creating}
              onClick={() => {
                setComposing(false);
                setName("");
                setCreateError("");
              }}
            >
              Cancel
            </Button>
          </div>
          {createError && <Notice kind="problem">{createError}</Notice>}
        </form>
      )}

      {error && <Notice kind="problem">{error}</Notice>}

      {loading && !data && (
        <p role="status" className="type-body text-text-muted">
          Loading studies…
        </p>
      )}

      {data && data.length === 0 && (
        <EmptyState
          line="Create your first study or start from a template."
          action={
            <div className="flex flex-wrap justify-center gap-3">
              {!composing && (
                <Button onClick={startCreating}>
                  <Plus aria-hidden /> New study
                </Button>
              )}
              <Button asChild variant="outline">
                <Link to="/repertoire">
                  Browse templates
                </Link>
              </Button>
            </div>
          }
        />
      )}

      {studies.length > 0 && (
        <div className="flex min-w-0 flex-col gap-3">
          {(studies.length > STUDIES_PER_PAGE || search) && (
            <Field label="Search studies">
              <Input
                type="search"
                value={search}
                onChange={(event) => {
                  setSearch(event.target.value);
                  setPage(0);
                }}
              />
            </Field>
          )}
          <Pagination {...results} label="Studies" onChange={setPage} />
          {results.rows.length === 0 ? (
            <p role="status" className="type-note text-text-muted">No matching studies.</p>
          ) : (
            <ul aria-label="Study results" className="overflow-hidden rounded-plate border border-border bg-surface divide-y divide-border">
              {results.rows.map(({ study, title }) => (
                <li key={study.id} className="flex items-center gap-2 px-3 py-1 sm:px-4">
                  <Link
                    to={`/studies/${encodeURIComponent(study.id)}`}
                    className="flex min-h-14 min-w-0 flex-1 items-center justify-between gap-3 rounded-control px-2 py-2 transition-colors duration-fast hover:bg-zone-9 focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
                    title={title}
                  >
                    <div className="flex min-w-0 flex-1 flex-col gap-1 sm:flex-row sm:items-center sm:justify-between sm:gap-3">
                      <span className="break-words type-body font-medium text-text">{title}</span>
                      <span className="type-caption text-text-muted sm:shrink-0">
                        {study.hasProtocol ? "Protocol ready" : "Setup in progress"}
                      </span>
                    </div>
                    <ChevronRight className="size-4 shrink-0 text-text-muted" aria-hidden />
                  </Link>
                  {hasRole(study.role, "delete") && (
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      aria-label={`Delete ${title}`}
                      onClick={() => {
                        setDeleteError("");
                        setDeleteTarget(study);
                      }}
                    >
                      <Trash2 aria-hidden />
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      <Dialog
        open={Boolean(deleteTarget)}
        onOpenChange={changeDeleteOpen}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete this study?</DialogTitle>
          </DialogHeader>
          <DialogBody>
            <DialogDescription>
              “{deleteName}” and its collected data will be permanently deleted. This can’t be undone.
            </DialogDescription>
            {deleteError && <Notice kind="problem" className="mt-3">{deleteError}</Notice>}
          </DialogBody>
          <DialogFooter className="border-0 pt-0">
            <Button variant="outline" disabled={deleting} onClick={() => changeDeleteOpen(false)}>
              Cancel
            </Button>
            <Button variant="danger" disabled={deleting} onClick={() => void remove()}>
              {deleting ? "Deleting…" : "Delete study"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
