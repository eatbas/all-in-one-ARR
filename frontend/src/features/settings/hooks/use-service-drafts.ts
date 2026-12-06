import { useCallback, useMemo, useState } from "react"

import { useAutosave } from "@/features/settings/hooks/use-autosave"
import { useUpdateServiceSettings } from "@/shared/lib/queries"
import { normaliseServiceUrl } from "@/shared/lib/api"
import type {
  ServiceConnection,
  ServiceName,
  UpdateServicePayload,
} from "@/shared/lib/api"

/** The API-key slots of `PUT /api/settings/services/{name}`. */
export type ApiKeyPayload = "api_key" | "api_key_2" | "api_key_3" | "api_key_4"

/** The raw, not yet acknowledged edits of one service card. */
interface ServiceDrafts {
  /** The edited URL, or `null` while the saved URL is shown. */
  url: string | null
  /** The edited chat id, or `null` while the saved chat id is shown. */
  chatId: string | null
  /** Typed API keys by payload slot; saved keys are never returned. */
  keys: Partial<Record<ApiKeyPayload, string>>
}

/** One autosave submission: the request body and the drafts it was built from. */
interface ServiceSubmission {
  payload: UpdateServicePayload
  drafts: ServiceDrafts
}

const NO_DRAFTS: ServiceDrafts = { url: null, chatId: null, keys: {} }

/**
 * Return `current` without the edits a successful save of `saved` stored.
 *
 * A draft is cleared only while it still holds the value that was submitted;
 * anything typed while the save was in flight is a newer edit and is kept, so
 * the autosave submits it next instead of the field reverting.
 */
function acknowledgeDrafts(
  current: ServiceDrafts,
  saved: ServiceDrafts,
): ServiceDrafts {
  const keys = { ...current.keys }
  for (const [payload, value] of Object.entries(saved.keys)) {
    const slot = payload as ApiKeyPayload
    if (keys[slot] === value) {
      delete keys[slot]
    }
  }
  return {
    url: current.url === saved.url ? null : current.url,
    chatId: current.chatId === saved.chatId ? null : current.chatId,
    keys,
  }
}

/** The saved values the URL and chat id drafts are compared against. */
interface SavedTextFields {
  savedUrl: string
  savedChatId: string
}

/** The request body for `drafts`, or `null` when nothing differs from the saved values. */
function buildPayload(
  drafts: ServiceDrafts,
  { savedUrl, savedChatId }: SavedTextFields,
  { hasUrl, hasChatId, keyPayloads }: ServiceDraftFields,
): UpdateServicePayload | null {
  const payload: UpdateServicePayload = {}
  if (hasUrl && drafts.url !== null && drafts.url.trim() !== savedUrl.trim()) {
    try {
      payload.url = normaliseServiceUrl(drafts.url)
    } catch {
      // Invalid URLs are left as-is so the server can reject them and the UI
      // can surface the error; do not silently swallow the user's input.
      payload.url = drafts.url
    }
  }
  if (
    hasChatId &&
    drafts.chatId !== null &&
    drafts.chatId.trim() !== savedChatId.trim()
  ) {
    payload.chat_id = drafts.chatId
  }
  for (const slot of keyPayloads) {
    const draft = drafts.keys[slot]
    if (draft) {
      payload[slot] = draft
    }
  }
  return Object.keys(payload).length > 0 ? payload : null
}

/** Which editable fields a service card shows. */
interface ServiceDraftFields {
  hasUrl: boolean
  hasChatId: boolean
  keyPayloads: readonly ApiKeyPayload[]
}

/** State and actions {@link useServiceDrafts} gives a service card. */
export interface ServiceDraftState {
  /** The URL shown in the field: the draft, else the saved URL. */
  url: string
  /** The chat id shown in the field: the draft, else the saved chat id. */
  chatId: string
  /** The typed API keys by payload slot. */
  keyDrafts: Partial<Record<ApiKeyPayload, string>>
  /** The shown URL differs from the saved one. */
  urlDirty: boolean
  /** The shown chat id differs from the saved one. */
  chatIdDirty: boolean
  /** Some edit is not saved yet (scheduled, in flight or failed). */
  hasUnsavedEdits: boolean
  /** A save of this service is in flight. */
  isSaving: boolean
  editUrl: (value: string) => void
  editChatId: (value: string) => void
  editKey: (slot: ApiKeyPayload, value: string) => void
  /** Save `body` immediately, outside the autosave (e.g. clearing a key). */
  save: (body: UpdateServicePayload) => void
}

/**
 * Drafts, debounced autosave and save acknowledgement for one service card.
 *
 * Each autosave carries the drafts it was built from, and a successful save
 * clears only the drafts still equal to what it stored (see
 * {@link acknowledgeDrafts}). Edits made while a save is in flight therefore
 * stay on screen and are saved next, rather than being replaced by the value
 * the earlier save acknowledged.
 */
export function useServiceDrafts({
  name,
  saved,
  hasUrl,
  hasChatId,
  keyPayloads,
}: ServiceDraftFields & {
  name: ServiceName
  saved: ServiceConnection | undefined
}): ServiceDraftState {
  const { mutate: updateServiceSettings, isPending: isSaving } =
    useUpdateServiceSettings()
  const [drafts, setDrafts] = useState<ServiceDrafts>(NO_DRAFTS)
  const [draftRevision, setDraftRevision] = useState(0)

  const savedUrl = saved?.url ?? ""
  const savedChatId = saved?.chat_id ?? ""
  const submission = useMemo<ServiceSubmission | null>(() => {
    const payload = buildPayload(
      drafts,
      { savedUrl, savedChatId },
      { hasUrl, hasChatId, keyPayloads },
    )
    return payload ? { payload, drafts } : null
  }, [drafts, savedUrl, savedChatId, hasUrl, hasChatId, keyPayloads])

  const edit = useCallback(
    (update: (current: ServiceDrafts) => ServiceDrafts) => {
      setDrafts(update)
      setDraftRevision((revision) => revision + 1)
    },
    [],
  )

  const editUrl = useCallback(
    (value: string) => edit((current) => ({ ...current, url: value })),
    [edit],
  )
  const editChatId = useCallback(
    (value: string) => edit((current) => ({ ...current, chatId: value })),
    [edit],
  )
  const editKey = useCallback(
    (slot: ApiKeyPayload, value: string) =>
      edit((current) => ({
        ...current,
        keys: { ...current.keys, [slot]: value },
      })),
    [edit],
  )

  const submit = useCallback(
    (next: ServiceSubmission, options?: { onSuccess?: () => void }) =>
      updateServiceSettings({ name, body: next.payload }, options),
    [name, updateServiceSettings],
  )

  const acknowledge = useCallback((stored: ServiceSubmission) => {
    setDrafts((current) => acknowledgeDrafts(current, stored.drafts))
  }, [])

  useAutosave({
    body: submission,
    draftRevision,
    mutate: submit,
    isPending: isSaving,
    onSuccess: acknowledge,
  })

  const save = useCallback(
    (body: UpdateServicePayload) => updateServiceSettings({ name, body }),
    [name, updateServiceSettings],
  )

  const url = drafts.url ?? savedUrl
  const chatId = drafts.chatId ?? savedChatId
  return {
    url,
    chatId,
    keyDrafts: drafts.keys,
    urlDirty: hasUrl && url.trim() !== savedUrl.trim(),
    chatIdDirty: hasChatId && chatId.trim() !== savedChatId.trim(),
    hasUnsavedEdits: submission !== null,
    isSaving,
    editUrl,
    editChatId,
    editKey,
    save,
  }
}
