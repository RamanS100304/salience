/**
 * Salience API contract.
 *
 * Everything in `./generated` is produced from the FastAPI OpenAPI schema by
 * `pnpm generate:types` and must never be edited by hand. This file is the
 * hand-written surface: it gives the raw generated shapes names that read well
 * at the call site, and it is the only thing application code should import.
 *
 * Deriving the aliases from the generated types rather than restating them is
 * the point. If the backend renames a field or adds an emotion, the alias moves
 * with it and every consumer fails to compile — which is exactly when you want
 * to find out (ADR-012).
 */

import type { components, operations, paths } from './generated/api';

export type { components, operations, paths };

/** Every named schema in the API, keyed by its Pydantic model name. */
export type Schemas = components['schemas'];

// ---------------------------------------------------------------- vocabulary
export type Vocabulary = Schemas['VocabularyResponse'];

/**
 * The eight approved emotion labels (ADR-015), as a closed union.
 *
 * Because this is derived from the schema, a palette or a switch statement that
 * fails to handle a new emotion becomes a compile error rather than a blank
 * slice in a chart.
 */
export type Emotion = NonNullable<Vocabulary['emotions']>[number];

export type RiskLevel = NonNullable<Vocabulary['risk_levels']>[number];

export type ExplanationTokenType = NonNullable<Vocabulary['token_types']>[number];

export type EmotionValence = 'negative' | 'neutral' | 'positive';

// --------------------------------------------------------------------- health
export type HealthResponse = Schemas['HealthResponse'];
export type ReadinessResponse = Schemas['ReadinessResponse'];
export type ReadinessCheck = Schemas['ReadinessCheck'];

// --------------------------------------------------------------------- errors
/** RFC 9457 Problem Details — the only error shape the API returns. */
export type ProblemDetail = Schemas['ProblemDetail'];
export type ErrorDetail = Schemas['ErrorDetail'];

// ------------------------------------------------------------------- auth
export type Role = Schemas['Role'];
export type Permission = Schemas['Permission'];

export type UserPublic = Schemas['UserPublic'];
export type CurrentUser = Schemas['CurrentUser'];
export type UserSettings = Schemas['UserSettingsRead'];

export type LoginRequest = Schemas['LoginRequest'];
export type LoginResponse = Schemas['LoginResponse'];
export type RegisterRequest = Schemas['RegisterRequest'];
export type TokenPair = Schemas['TokenPair'];
export type SessionSummary = Schemas['SessionSummary'];
export type AcceptedResponse = Schemas['AcceptedResponse'];

// ------------------------------------------------- M3: the conversation model
//
// Named after the domain rather than after the generated component, because the
// generated names carry FastAPI's generic mangling — `Page_PersonRead_` is not
// something anyone should have to type at a call site.
//
// `SessionSummary` above is an *authentication* session. Everything here is a
// *conversation* session, and the names keep that distinction visible.

export type AgeBand = Schemas['AgeBand'];
export type SessionChannel = Schemas['SessionChannel'];
export type SessionStatus = Schemas['SessionStatus'];
export type Speaker = Schemas['Speaker'];

export type PersonSort = Schemas['PersonSort'];
export type ConversationSessionSort = Schemas['SessionSort'];
export type SortDirection = Schemas['SortDirection'];

export type Person = Schemas['PersonRead'];
export type PersonCreate = Schemas['PersonCreate'];
export type PersonUpdate = Schemas['PersonUpdate'];

export type ConversationSession = Schemas['ConversationSessionRead'];
export type ConversationSessionCreate = Schemas['ConversationSessionCreate'];
export type ConversationSessionUpdate = Schemas['ConversationSessionUpdate'];

export type Message = Schemas['MessageRead'];
export type MessageCreate = Schemas['MessageCreate'];
export type MessageUpdate = Schemas['MessageUpdate'];
export type MessageBulkCreate = Schemas['MessageBulkCreate'];
export type MessageBulkResult = Schemas['MessageBulkResult'];

// ------------------------------------------------------------------ envelopes
export type PageMeta = Schemas['PageMeta'];
export type CursorMeta = Schemas['CursorMeta'];

export type PersonPage = Schemas['Page_PersonRead_'];
export type ConversationSessionPage = Schemas['Page_ConversationSessionRead_'];
export type UserPage = Schemas['Page_UserPublic_'];

/**
 * A transcript slice. Cursor-paginated, because a conversation is append-only.
 *
 * Since M4 each item is a `TranscriptMessage` — a `Message` plus its latest
 * `analysis` — so a `Message` is still assignable to an item, and code written
 * against M3b's shape compiles unchanged.
 */
export type TranscriptPage = Schemas['CursorPage_TranscriptMessage_'];

// -------------------------------------------------------- M4: the AI contract
//
// `AnalysisResult` is the frozen JSON from the project brief — the shape every
// provider, mock or MentalBERT, returns. It arrives nested under
// `Prediction.result`, with the prediction's lifecycle beside it rather than
// inside it, so the contract reaches the interface exactly as specified.

export type AnalysisResult = Schemas['AnalysisResult'];
export type ExplanationToken = Schemas['ExplanationToken'];

export type PredictionStatus = Schemas['PredictionStatus'];
export type Prediction = Schemas['PredictionRead'];
export type PredictionError = Schemas['PredictionError'];
export type PredictionModels = Schemas['PredictionModels'];
export type PredictionPage = Schemas['Page_PredictionRead_'];

export type ModelKind = Schemas['ModelKind'];
export type ModelVersion = Schemas['ModelVersionRead'];
export type ModelComponent = Schemas['ModelComponent'];
export type ActiveModels = Schemas['ActiveModels'];

// M9 — what the running provider says about its models (ADR-080)
export type ModelInformation = Schemas['ModelInformation'];
export type ModelDescription = Schemas['ModelDescription'];
export type ModelSummary = Schemas['ModelSummary'];
export type RiskBand = Schemas['RiskBand'];
export type EmotionDescription = Schemas['EmotionDescription'];

export type TranscriptMessage = Schemas['TranscriptMessage'];

export type SessionAnalysisResult = Schemas['SessionAnalysisResult'];
export type SessionAnalysisProgress = Schemas['SessionAnalysisProgressRead'];
export type MessageAnalysisOutcome = Schemas['MessageAnalysisOutcome'];

// ------------------------------------------------------ M5a: annotation
//
// Notes and tags — what people thought about a turn. Every role may annotate a
// turn it can read (ADR-044). Each user tags with their own vocabulary, and
// `PUT /messages/{id}/tags` replaces only the caller's own tags (ADR-045).
//
// The transcript already carries what the workspace draws per turn:
// `TranscriptMessage.tags` and `TranscriptMessage.note_count`, both optional, so
// a `Message` is still assignable to a transcript item.

/** Who wrote a note or applied a tag: a name and a role, never an address. */
export type Annotator = Schemas['Annotator'];

export type ReviewerNote = Schemas['ReviewerNoteRead'];
export type ReviewerNoteCreate = Schemas['ReviewerNoteCreate'];
/** An edit. `revision` is the one the editor last read; a stale one answers 409. */
export type ReviewerNoteUpdate = Schemas['ReviewerNoteUpdate'];
export type ReviewerNoteRevision = Schemas['ReviewerNoteRevisionRead'];
export type ReviewerNotePage = Schemas['Page_ReviewerNoteRead_'];
export type ReviewerNoteRevisionPage = Schemas['Page_ReviewerNoteRevisionRead_'];

/** A palette slot, never a colour value — map each one to a design token. */
export type TagColor = Schemas['TagColor'];
export type Tag = Schemas['TagRead'];
export type TagCreate = Schemas['TagCreate'];
export type TagPage = Schemas['Page_TagRead_'];

/** A tag as it sits on a turn, with who applied it and when. */
export type AppliedTag = Schemas['AppliedTag'];
export type MessageTags = Schemas['MessageTags'];
export type MessageTagsUpdate = Schemas['MessageTagsUpdate'];

// ------------------------------------------------------- M6: analytics
//
// Three reads, each one statement over the caller's read scope (ADR-054):
// `GET /analytics/overview`, `/analytics/persons/{id}` and
// `/analytics/sessions/{id}`. Every figure that cannot be computed is `null`,
// never absent and never 0. Distributions list every label in the
// vocabulary's own order, zeros included. Dates are local calendar days in
// `range.timezone`, which the server answers with the canonical IANA name it
// used (ADR-055).

export type Granularity = Schemas['Granularity'];
/** The window a read covers, as the server resolved it. */
export type AnalyticsRange = Schemas['AnalyticsRange'];
/** A mean with its sample standard deviation; `sd` is null below two values. */
export type Spread = Schemas['Spread'];
/** A turn named beside a figure: enough to link to it and quote it. */
export type TurnReference = Schemas['TurnReference'];
export type AnalyticsKpis = Schemas['AnalyticsKpis'];
export type RiskCount = Schemas['RiskCount'];
export type EmotionCount = Schemas['EmotionCount'];
export type TrendPoint = Schemas['TrendPoint'];
export type ActivityDay = Schemas['ActivityDay'];
/** One cell of the risk transition matrix; all nine are always present. */
export type RiskTransition = Schemas['RiskTransition'];
export type SessionAnalyticsRow = Schemas['SessionAnalyticsRow'];
export type AnalyticsOverview = Schemas['AnalyticsOverview'];
export type PersonReference = Schemas['PersonReference'];
export type PersonAnalytics = Schemas['PersonAnalytics'];
export type SessionAnalyticsHeader = Schemas['SessionAnalyticsHeader'];
export type TurnPoint = Schemas['TurnPoint'];
export type SessionAnalytics = Schemas['SessionAnalytics'];

// The M6 review: who needs attention, and which way risk is going. A high-risk
// turn is "reviewed" once it carries a live reviewer note.
export type RiskDirection = NonNullable<Schemas['AttentionItem']['direction']>;
export type ReviewNote = Schemas['ReviewNote'];
export type FlaggedMessage = Schemas['FlaggedMessage'];
export type AttentionItem = Schemas['AttentionItem'];
/** M8: who "Risk rising" counts, by name, peaks as levels. */
export type RisingPerson = Schemas['RisingPerson'];

// --------------------------------------------------------- M7: reports
//
// A report is asked for (`POST /reports`, 202, PENDING), made after the
// response, and followed with `GET /reports/{id}` to READY, FAILED or
// WITHDRAWN (ADR-067). The request is a union discriminated on `scope`: a
// conversation, whole, or a person over local dates (ADR-068). A report is its
// requester's; `report:read_all` (Admin) sees everyone's (ADR-072). It is
// withdrawn, and can no longer be downloaded, once what it describes is
// deleted (ADR-071). Its requester may erase it, row and file, and clear all
// of their own at once; `report:delete_all` (Admin) may erase anyone's
// (ADR-075).

export type ReportScope = Schemas['ReportScope'];
export type ReportStatus = Schemas['ReportStatus'];
export type ConversationReportRequest = Schemas['ConversationReportRequest'];
export type PersonReportRequest = Schemas['PersonReportRequest'];
export type ReportRequest = ConversationReportRequest | PersonReportRequest;
export type Report = Schemas['ReportRead'];
export type ReportPage = Schemas['Page_ReportRead_'];
export type ReportsCleared = Schemas['ReportsCleared'];

// ---------------------------------------------------------- M8: search
//
// Three reads under the caller's read scope (ADR-076): `GET /search` for the
// command palette, `GET /search/messages` for the search page (words and
// facets, a page at a time, the total in the same statement) and
// `GET /search/facets` for the reviewer and tag values the page offers. A
// message carries its latest analysis, so the web app marks a rating below
// `high_risk_threshold` uncertain as it does everywhere (ADR-063). A snippet is
// plain text in parts; `match` parts are what the search found.

export type SearchSort = Schemas['SearchSort'];
export type ReviewState = Schemas['ReviewState'];
export type SnippetPart = Schemas['SnippetPart'];
export type SearchAnalysis = Schemas['SearchAnalysis'];
export type SearchTag = Schemas['SearchTag'];
export type MessageHit = Schemas['MessageHit'];
export type AppliedSearch = Schemas['AppliedSearch'];
export type MessageSearchResults = Schemas['MessageSearchResults'];
export type PersonHit = Schemas['PersonHit'];
export type ConversationHit = Schemas['ConversationHit'];
export type QuickSearch = Schemas['QuickSearch'];
export type NoteAuthorFacet = Schemas['NoteAuthorFacet'];
export type TagFacet = Schemas['TagFacet'];
export type SearchFacets = Schemas['SearchFacets'];

// ------------------------------------------------- audit viewer (ADR-082)
//
// Two Admin-only reads (`audit:read`): `GET /audit-logs`, entries newest first
// with who made each one and what it was about, named as it reads now; and
// `GET /audit-logs/actors`, whom the "who" filter offers. An entry carries
// facts, not sentences: the web app words each `AuditActionName` for a
// clinician, exhaustively, so an action added to the API stops the build.

export type AuditActionName = Schemas['AuditActionName'];
export type AuditNoAccount = Schemas['AuditNoAccount'];
export type AuditSubjectKind = Schemas['AuditSubjectKind'];
export type AuditActor = Schemas['AuditActor'];
export type AuditSubject = Schemas['AuditSubject'];
export type AuditEntry = Schemas['AuditEntry'];
export type AppliedAuditFilters = Schemas['AppliedAuditFilters'];
export type AuditEntryPage = Schemas['AuditEntryPage'];
export type AuditActors = Schemas['AuditActors'];
