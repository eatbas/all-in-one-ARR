import { useMemo, useState } from "react"

import { Button } from "@/shared/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/shared/components/ui/card"
import { Input } from "@/shared/components/ui/input"
import {
  ConnectionBadge,
  type ConnectionState,
} from "@/shared/components/connection-badge"
import {
  ActionWithHelp,
  Field,
} from "@/features/settings/components/settings-form"
import { useServiceDrafts } from "@/features/settings/hooks/use-service-drafts"
import { cn } from "@/shared/lib/utils"
import type { ServiceTab } from "@/shared/lib/services"
import {
  useGeneralSettings,
  useServiceSettings,
  useServiceStatuses,
  useTestService,
  useUpdateOmdbBudget,
} from "@/shared/lib/queries"
import { isLikelyInternalUrl } from "@/shared/lib/api"

/** UI metadata for the API-key slots a service tab can declare. */
const API_KEY_FIELDS = [
  {
    field: "apiKey",
    payload: "api_key",
    setFlag: "api_key_set",
    label: "API key",
  },
  {
    field: "apiKey2",
    payload: "api_key_2",
    setFlag: "api_key_2_set",
    label: "API key 2 (optional)",
  },
  {
    field: "apiKey3",
    payload: "api_key_3",
    setFlag: "api_key_3_set",
    label: "API key 3 (optional)",
  },
  {
    field: "apiKey4",
    payload: "api_key_4",
    setFlag: "api_key_4_set",
    label: "API key 4 (optional)",
  },
] as const

type ApiKeyFieldMeta = (typeof API_KEY_FIELDS)[number]

/**
 * The hint beside a URL or chat id field: a pending save wins, then an edit
 * that is not saved yet, then whether a value is saved at all.
 */
function textFieldHint({
  isSaving,
  dirty,
  savedValue,
}: {
  isSaving: boolean
  dirty: boolean
  savedValue: string
}): string {
  if (isSaving) return "Saving…"
  if (dirty) return "Unsaved"
  return savedValue ? "Saved" : "Not set"
}

/**
 * Edit a service connection (URL / API key / chat id) and test it.
 * `apiKeyLabel` renames the primary key field and its saved-state help (Plex:
 * "X-Plex-Token", Telegram: "Bot token"); `testLabel` renames the test button
 * and `testHelp` its help (Telegram: "Send test message", which posts to the
 * chat). The test runs against the saved credentials, so it is disabled while
 * any edit on the card is unsaved or being saved: what is shown is what is
 * tested.
 */
export function ServiceConnectionCard({
  name,
  label,
  fields,
  apiKeyLabel,
  testLabel = "Test connection",
  testHelp = "Checks the saved credentials or token without changing settings.",
}: ServiceTab) {
  const { data: services } = useServiceSettings()
  const { data: statuses } = useServiceStatuses()
  const test = useTestService()
  const current = services?.[name]

  // Every managed service carries an API key; only some also carry a URL, and
  // OMDb additionally declares up to three optional rotation-key slots.
  const hasUrl = fields.includes("url")
  const hasChatId = fields.includes("chatId")
  const keyFields = useMemo(
    () => API_KEY_FIELDS.filter((key) => fields.includes(key.field)),
    [fields],
  )
  const keyPayloads = useMemo(
    () => keyFields.map((key) => key.payload),
    [keyFields],
  )
  const {
    url,
    chatId,
    keyDrafts,
    urlDirty,
    chatIdDirty,
    hasUnsavedEdits,
    isSaving,
    editUrl,
    editChatId,
    editKey,
    save,
  } = useServiceDrafts({ name, saved: current, hasUrl, hasChatId, keyPayloads })
  const savedUrl = current?.url ?? ""
  const savedChatId = current?.chat_id ?? ""

  const urlLooksInternal = hasUrl && isLikelyInternalUrl(url)

  // The badge reflects both whether the API key is set and the live status
  // snapshot from the background checker.
  const configured = current?.api_key_set ?? false
  const snapshot = statuses?.services?.[name]
  const connectionState: ConnectionState = !configured
    ? "not-set"
    : snapshot === undefined
      ? "checking"
      : snapshot.ok
        ? "connected"
        : "offline"

  const urlHint = textFieldHint({
    isSaving,
    dirty: urlDirty,
    savedValue: savedUrl,
  })
  const chatIdHint = textFieldHint({
    isSaving,
    dirty: chatIdDirty,
    savedValue: savedChatId,
  })
  function keyHint(key: ApiKeyFieldMeta): string {
    if (keyDrafts[key.payload]) return "Unsaved"
    return current?.[key.setFlag] ? "Saved" : "Not set"
  }

  function keyLabel(key: ApiKeyFieldMeta): string {
    return key.payload === "api_key" && apiKeyLabel ? apiKeyLabel : key.label
  }

  function keyHelpText(key: ApiKeyFieldMeta): string {
    if (key.payload !== "api_key") {
      return "Optional rotation key: lookups switch to it when the previous key hits its daily request limit."
    }
    return apiKeyLabel
      ? `${apiKeyLabel} saved server-side. Existing tokens are never returned to the browser.`
      : "API key saved server-side. Existing keys are never returned to the browser."
  }

  function clearSavedKey(key: ApiKeyFieldMeta) {
    // Extras are cleared by saving an explicit empty value (the regular
    // convention is "blank keeps current", so blanking alone cannot clear).
    save({ [key.payload]: "" })
  }

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between gap-4 space-y-0">
        <div>
          <CardTitle>{label}</CardTitle>
          <CardDescription>Connection settings for {label}.</CardDescription>
        </div>
        <ConnectionBadge state={connectionState} detail={snapshot?.detail} />
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {hasUrl ? (
          <Field
            label="URL"
            hint={urlHint}
            helpText="Base URL for this service, including protocol and port when required."
          >
            <Input
              value={url}
              onChange={(event) => editUrl(event.target.value)}
              placeholder="http://host:port"
            />
            {urlLooksInternal ? (
              <p className="text-xs text-amber-600 dark:text-amber-400">
                This hostname may not be reachable from your browser. Use the
                external IP or hostname if you want dashboard and trending links
                to work.
              </p>
            ) : null}
          </Field>
        ) : null}
        {keyFields.map((key) => (
          <Field
            key={key.payload}
            label={keyLabel(key)}
            hint={keyHint(key)}
            helpText={keyHelpText(key)}
          >
            <Input
              type="password"
              value={keyDrafts[key.payload] ?? ""}
              onChange={(event) => editKey(key.payload, event.target.value)}
              placeholder="Leave blank to keep current"
              aria-label={keyLabel(key)}
            />
            {key.payload !== "api_key" && current?.[key.setFlag] ? (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="self-start text-muted-foreground"
                onClick={() => clearSavedKey(key)}
              >
                Remove this key
              </Button>
            ) : null}
          </Field>
        ))}
        {hasChatId ? (
          <Field
            label="Chat id"
            hint={chatIdHint}
            helpText="Numeric chat id (negative for groups) or @channel username the bot posts to."
          >
            <Input
              value={chatId}
              onChange={(event) => editChatId(event.target.value)}
              placeholder="-1001234567890 or @channel"
              aria-label="Chat id"
            />
          </Field>
        ) : null}
        <div className="flex flex-wrap gap-3">
          <ActionWithHelp label={testLabel} helpText={testHelp}>
            <Button
              variant="outline"
              onClick={() => test.mutate(name)}
              disabled={test.isPending || hasUnsavedEdits || isSaving}
            >
              {testLabel}
            </Button>
          </ActionWithHelp>
        </div>
        {test.data ? (
          <p
            className={cn(
              "text-sm",
              test.data.ok
                ? "text-emerald-600 dark:text-emerald-400"
                : "text-destructive",
            )}
          >
            {test.data.detail}
          </p>
        ) : null}
        {name === "omdb" ? (
          <OmdbBudgetSection
            configuredKeys={
              keyFields.filter((key) => Boolean(current?.[key.setFlag])).length
            }
          />
        ) : null}
      </CardContent>
    </Card>
  )
}

/**
 * Editable per-key daily OMDb budget, shown beneath the Test connection block
 * on the OMDb tab. The value commits on blur, clamped to OMDb's free-tier
 * bounds; the summary line shows the effective daily total across the
 * configured keys.
 */
function OmdbBudgetSection({ configuredKeys }: { configuredKeys: number }) {
  const { data: general } = useGeneralSettings()
  const updateBudget = useUpdateOmdbBudget()
  const saved = general?.omdb_daily_budget_per_key ?? 800
  const [draft, setDraft] = useState<string | null>(null)

  function commit() {
    if (draft === null) return
    const trimmed = draft.trim()
    setDraft(null)
    // An emptied or unparseable input reverts to the saved value rather than
    // committing an accidental clamp-to-minimum.
    if (!trimmed) return
    // A number input only ever yields a valid float string or "" (handled
    // above), and the clamp folds even scientific-notation overflow back to
    // the bounds, so no separate finiteness guard is needed.
    const clamped = Math.max(100, Math.min(Math.round(Number(trimmed)), 1000))
    if (clamped !== saved) {
      updateBudget.mutate(clamped)
    }
  }

  return (
    <Field
      label="Daily request budget per key"
      hint={updateBudget.isPending ? "Saving…" : "Saved"}
      helpText="OMDb's free tier allows 1,000 requests per key per day; the default of 800 leaves headroom for poster lookups. The rating backfill spends at most this many requests per key per day."
    >
      <Input
        type="number"
        min={100}
        max={1000}
        step={50}
        value={draft ?? String(saved)}
        onChange={(event) => setDraft(event.target.value)}
        onBlur={commit}
        aria-label="Daily request budget per key"
      />
      <p className="text-xs text-muted-foreground">
        {configuredKeys > 0
          ? `${saved} × ${configuredKeys} key${configuredKeys === 1 ? "" : "s"} = ${saved * configuredKeys} rating lookups/day`
          : "No API key configured — the rating backfill is skipped."}
      </p>
    </Field>
  )
}
