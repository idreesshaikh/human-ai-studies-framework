/* Small pure helpers for wording and behaviour that several screens share.
 * Kept free of React; scripts/ui-regression.mjs checks the rendered states. */
/** Longest study name a researcher can enter. */
export const NAME_MAX_LENGTH = 80;

export function conditionLabel(value: string): string {
  return value.replace(/[-_]+/g, " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase())
    .replace(/\bAi\b/g, "AI");
}

export function clampName(name: string): string {
  return name.slice(0, NAME_MAX_LENGTH);
}

/** What an error should say to a person. A server sentence is kept; a
 * transport string (`GET https://… HTTP 404`) or a bare `Error:` prefix is
 * never shown. */
export function plainErrorMessage(e: unknown, fallback: string): string {
  const message = (e as { message?: unknown } | null | undefined)?.message;
  const text =
    typeof message === "string" ? message : typeof e === "string" ? e : "";
  const clean = text.replace(/^\s*(?:[A-Za-z]*Error):\s*/, "").trim();
  if (!clean) return fallback;
  if (/\bhttps?:\/\//i.test(clean) || /\bHTTP \d{3}\b/.test(clean)) return fallback;
  return clean;
}

/** A study with no applied protocol answers its protocol-dependent reads with
 * a 404 or a "no protocol" sentence. */
export function isMissingProtocolError(e: unknown): boolean {
  if (e && typeof e === "object") {
    const { status, message } = e as { status?: unknown; message?: unknown };
    if (status === 404) return true;
    if (typeof message === "string" && /no protocol/i.test(message)) return true;
  }
  return false;
}

export const APPLY_PROTOCOL_FIRST = "Apply the protocol first, in Setup.";
export const OPEN_SETUP = "Open Setup";
export const PLAN_EMPTY_TITLE = "Plan once you have a protocol";
export const PLAN_EMPTY_BODY =
  "Sample size depends on your design and analysis. Describe your study in Setup, then come back.";
export const DATA_EMPTY_TITLE = "No data yet";
export const DATA_EMPTY_BODY =
  "Sessions appear here once a protocol is applied and participants have joined.";

export function libraryFreshness(status: {
  lastRefresh?: { ageDays: number; status: string } | null;
  candidates?: { new: number };
} | null): string {
  if (!status) return "Checking library freshness…";
  const waiting = status.candidates?.new ?? 0;
  const latest = status.lastRefresh;
  if (!latest) return `Never refreshed. ${waiting} candidates awaiting review.`;
  if (latest.status === "failed") return `The last library refresh failed; ${waiting} candidates waiting.`;
  return `Library last refreshed ${latest.ageDays} days ago${latest.status === "partial" ? " (some sources were unavailable)" : ""}; ${waiting} candidates waiting.`;
}

export function describeMintError(e: unknown): string {
  if (isMissingProtocolError(e)) return APPLY_PROTOCOL_FIRST;
  return plainErrorMessage(e, "Could not create links. Check your connection and try again.");
}

export const MINT_COUNT_HINT = "Enter a whole number from 1 to 100.";

/** null when the text is a valid link count, otherwise the hint to show. */
export function mintCountProblem(text: string): string | null {
  const t = text.trim();
  if (!/^\d+$/.test(t)) return MINT_COUNT_HINT;
  const n = Number(t);
  return n >= 1 && n <= 100 ? null : MINT_COUNT_HINT;
}

export const GRAIN_OPTIONS = [
  { value: "participant", label: "Per participant" },
  { value: "session", label: "Per session" },
] as const;

const TOKEN_LABELS: Record<string, string> = {
  stuck: "Stuck prompts",
  fatigue: "Fatigue probes",
  ideHealth: "IDE health",
  session: "Session",
  output: "Output",
  metrics: "Code metrics",
  tern: "TERN",
  "agent-capture": "Agent capture",
  "workspace-snapshot": "Workspace snapshots",
  "participant-git": "Git history",
  "task-harness": "Task outcomes",
  "agent-derived": "Derived AI measures",
};

const STATE_LABELS: Record<string, string> = {
  enabled: "Configured",
  disabled: "Off",
  "external-required": "Separate runner needed",
  unsupported: "Not supported",
  unavailable: "Not configured",
};

/** A producer's configuration state as words. */
export function producerStateLabel(state: string): string {
  return STATE_LABELS[state] ?? captureTokenLabel(state);
}

/** A raw event type (agent.prompt_sent) as words. */
export function eventTypeLabel(type: string): string {
  return captureTokenLabel(type.replace(/\./g, " "));
}

/** A capture instrument or producer id as words. */
export function captureTokenLabel(token: string): string {
  const known = TOKEN_LABELS[token];
  if (known) return known;
  const words = token
    .replace(/[-_]+/g, " ")
    .replace(/([a-z0-9])([A-Z])/g, "$1 $2")
    .trim()
    .toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** The roster heading counts links, not people: a link nobody has opened is
 * not an enrolment. */
export function enrollmentHeading(
  created: number,
  redeemed: number,
  revoked = 0,
): { title: string; detail: string } {
  if (created === 0) return { title: "Invite participants", detail: "" };
  return {
    title: `${created} ${created === 1 ? "link" : "links"} created`,
    detail: revoked ? `${redeemed} redeemed, ${revoked} revoked` : `${redeemed} redeemed`,
  };
}

/** After deciding a move by keyboard, where focus should go: the next card
 * still waiting on a decision (later ones first, then earlier), otherwise the
 * decided card's own Undo. */
export function nextFocusAfterDecision(
  moves: { moveId: string; status: string }[],
  decidedId: string,
):
  | { kind: "move"; moveId: string }
  | { kind: "undo"; moveId: string } {
  const at = moves.findIndex((m) => m.moveId === decidedId);
  const order = [...moves.slice(at + 1), ...moves.slice(0, Math.max(at, 0))];
  const next = order.find(
    (m) => m.moveId !== decidedId && m.status === "proposed",
  );
  return next
    ? { kind: "move", moveId: next.moveId }
    : { kind: "undo", moveId: decidedId };
}

/** The registry's generated match reason, in plain words. */
export function plainMatchReason(text: string): string {
  return text.replace(/^Describes itself with:/, "Matches:");
}

/** After a researcher decides a card, should the assistant be asked for its
 * next turn? Only when nothing else in that reply is still waiting on them;
 * deciding one of several pending cards just records the decision. `cards` is
 * the latest assistant turn's moves as they were BEFORE this decision. */
export function shouldFollowUpAfterDecision(
  cards: { moveId: string; status: string }[],
  decidedId: string,
  status: string = "accepted",
): boolean {
  if (status === "proposed") return false;
  if (!cards.some((c) => c.moveId === decidedId)) return false;
  return !cards.some((c) => c.moveId !== decidedId && c.status === "proposed");
}

/** The word a decided card wears: it matches the button that decided it. */
export function moveStateLabel(status: string, kind: string): string {
  if (status === "rejected") return "Rejected";
  if (status === "superseded") return "Replaced";
  if (status !== "accepted") return "";
  if (kind === "merge-templates") return "Merged";
  return kind === "caution" ? "Noted" : "Accepted";
}

const MOVE_NOUN: Record<string, string> = {
  "add-rq": "research question",
  "choose-template": "design",
  "set-parameter": "setting",
  "set-field": "setting",
  "declare-task": "task",
  "add-instrument": "instrument",
  "reconfigure-instrument": "instrument setting",
  "add-measure": "measure",
  "merge-templates": "design",
  "prescribe-statistics": "analysis plan",
  "set-plan": "plan change",
};

/* The turn sent on the researcher's behalf after they decide a card. A
 * rejection names the kind of card, never its text, so it cannot be read back
 * as a new study idea. */
export function rejectedMoveText(kind: string): string {
  return `I rejected the proposed ${MOVE_NOUN[kind] ?? "choice"}.`;
}
export const acceptedMoveText = (proposal: string) => `I accepted: ${proposal}`;
export const notedMoveText = (proposal: string) => `I noted the caution about ${proposal}`;
export const acceptedBatchText = (count: number) => `I accepted ${count} proposed choices together.`;

/** A proposal as the review prints it: no "Declare the task:" template prefix
 * and no doubled full stop. */
export function cleanProposalText(text: string): string {
  const t = text
    .replace(/^\s*declare the task\s*:\s*/i, "")
    .replace(/(?<!\.)\.\.(?!\.)/g, ".")
    .trim();
  return t.charAt(0).toUpperCase() + t.slice(1);
}

/** Which of the dialog's outcome options the researcher already accepted as
 * measure cards in chat (by the patch value, else the proposal text). */
export function measureOptionsFromMoves(
  moves: {
    status: string;
    kind: string;
    proposal: string;
    patch?: unknown;
  }[],
  options: string[],
): string[] {
  const texts = moves
    .filter((m) => m.status === "accepted" && m.kind === "add-measure")
    .map((m) => {
      const patch = m.patch as { section?: string; value?: unknown } | undefined;
      const raw = patch?.section === "measures" ? patch.value : "";
      const value = (Array.isArray(raw) ? raw : [raw]).map((item) =>
        typeof item === "string" ? item : item && typeof item === "object" && "construct" in item ? String(item.construct) : "",
      ).join(" ");
      return `${value} ${m.proposal}`.toLowerCase();
    });
  return options.filter((o) => texts.some((t) => t.includes(o.toLowerCase())));
}

export const MEASURE_LABELS: Record<string, string> = {
  "time to first green": "Time to first passing test",
  "test success": "Tests pass (yes/no)",
  "overall workload": "Workload (6-item raw TLX)",
  "overall workload (adapted TLX)": "Workload (5-item adapted TLX)",
  "self-rated comprehension": "Self-rated code understanding",
  "self-reported AI use": "Self-reported AI use",
};

const EYEBROW_BY_SECTION: Record<string, string> = {
  researchQuestions: "Research question",
  design: "Design",
  participants: "Participants",
  conditions: "Conditions",
  measures: "Measure",
  instruments: "Instrument",
  statisticalPlan: "Analysis",
  ethics: "Ethics",
};

export const PLAN_PART_LABEL: Record<string, string> = {
  "study-design": "Study design",
  "study-setup": "Study setup",
  questions: "Research questions",
  design: "Design",
  participants: "Participants",
  task: "Task and session",
  measures: "Outcome measures",
  title: "Title",
};

/** The plan fields a card can set, as its rows name them. */
export const PLAN_FIELD_LABEL: Record<string, string> = {
  title: "Title",
  researchQuestions: "Research questions",
  design: "Design",
  conditions: "Conditions",
  participantDescription: "Who",
  plannedParticipants: "How many",
  taskDescription: "Task",
  sessionMinutes: "Session length",
  measureIds: "Measures",
};

/** One plan value in plain words; lists come back as items. */
export function planValueText(
  field: string,
  value: unknown,
  names: Record<string, string> = {},
): string[] {
  if (Array.isArray(value)) {
    const items = value.map((v) => String(v).trim()).filter(Boolean);
    if (items.length === 0) return [];
    if (field === "conditions") return [items.join(" vs ")];
    if (field === "measureIds") return items.map((id) => MEASURE_LABELS[names[id]] ?? names[id] ?? id);
    return items;
  }
  if (value === undefined || value === null || value === "" || value === 0) return [];
  if (field === "design") {
    return [value === "within-subjects"
      ? "Within-subjects, counterbalanced"
      : "Between-subjects, two groups"];
  }
  if (field === "plannedParticipants") return [`${value} participants`];
  if (field === "sessionMinutes") return [`${value} minutes`];
  return [String(value)];
}

const EYEBROW_BY_KIND: Record<string, string> = {
  "add-rq": "Research question",
  "choose-template": "Design",
  "merge-templates": "Design",
  "set-parameter": "Setting",
  "set-field": "Setting",
  "declare-task": "Task",
  "add-instrument": "Instrument",
  "reconfigure-instrument": "Instrument",
  "add-measure": "Measure",
  "prescribe-statistics": "Analysis",
  caution: "Caution",
};

/** The card's eyebrow: a human noun matching the draft rail's sections. A
 *  patch that names its section wins over the move kind. */
export function moveEyebrow(kind: string, patch?: unknown): string {
  const part = (patch as { part?: unknown } | undefined)?.part;
  if (kind === "set-plan" && typeof part === "string") {
    return PLAN_PART_LABEL[part] ?? "Plan";
  }
  const section = (patch as { section?: unknown } | undefined)?.section;
  if (kind !== "caution" && typeof section === "string" && EYEBROW_BY_SECTION[section]) {
    return EYEBROW_BY_SECTION[section];
  }
  return EYEBROW_BY_KIND[kind] ?? "Setting";
}

/** Composer prefill for the rail's "Next" button. Drafted for the researcher
 *  to edit; never sent. */
export function nextStepPrompt(sectionLabel: string): string {
  return `Propose the ${sectionLabel.toLowerCase()} for this study.`;
}
