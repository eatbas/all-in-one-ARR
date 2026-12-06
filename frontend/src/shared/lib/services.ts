import type { ServiceName } from "@/shared/lib/api"

type ServiceField =
  "url" | "apiKey" | "apiKey2" | "apiKey3" | "apiKey4" | "chatId"

export interface ServiceTab {
  name: ServiceName
  label: string
  fields: readonly ServiceField[]
  /**
   * Public homepage for API-key-only services that have no self-hosted web
   * UI; shown as the card link when no URL setting exists.
   */
  homepage?: string
  /**
   * Label for the primary key field when the service does not call it an
   * "API key" (Plex stores its X-Plex-Token in the same slot).
   */
  apiKeyLabel?: string
  /**
   * Label of the test button when "Test connection" undersells it (Telegram's
   * test posts a real message to the chat).
   */
  testLabel?: string
  /** Help text of the test button, when the default does not describe it. */
  testHelp?: string
}

/**
 * The managed integration services, in display order. This is the single source
 * of truth used by both the Settings tabs and the Lists status dashboard.
 */
export const SERVICE_TABS: readonly ServiceTab[] = [
  { name: "seer", label: "Seer", fields: ["url", "apiKey"] },
  { name: "sonarr", label: "Sonarr", fields: ["url", "apiKey"] },
  { name: "radarr", label: "Radarr", fields: ["url", "apiKey"] },
  {
    name: "tmdb",
    label: "TMDB",
    fields: ["apiKey"],
    homepage: "https://www.themoviedb.org/",
  },
  {
    name: "omdb",
    label: "OMDb",
    // One primary key plus up to three optional rotation keys: lookups rotate
    // to the next key when one hits its daily request limit.
    fields: ["apiKey", "apiKey2", "apiKey3", "apiKey4"],
    homepage: "https://www.omdbapi.com/",
  },
  { name: "sabnzbd", label: "SABnzbd", fields: ["url", "apiKey"] },
  { name: "qbittorrent", label: "qBittorrent", fields: ["url", "apiKey"] },
  {
    name: "plex",
    label: "Plex",
    fields: ["url", "apiKey"],
    apiKeyLabel: "X-Plex-Token",
  },
  {
    name: "telegram",
    label: "Telegram",
    // The bot token lives in the API-key slot; the chat id is not a secret.
    fields: ["apiKey", "chatId"],
    apiKeyLabel: "Bot token",
    homepage: "https://core.telegram.org/bots",
    testLabel: "Send test message",
    testHelp:
      "Checks the saved bot token, then posts a test message to the chat. Nothing else is changed.",
  },
]

/** Every tab value that can be persisted in the settings active-tab store. */
export const VALID_TAB_VALUES: readonly string[] = [
  "general",
  "database",
  "trakt",
  ...SERVICE_TABS.map((tab) => tab.name),
]
