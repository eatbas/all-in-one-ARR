import type {
  DashboardRange,
  DeletarrLibraryType,
  TrendingQuery,
  TrendingSearchQuery,
} from "@/shared/lib/api"

/** Stable query keys so mutations can target invalidations precisely. */
export const queryKeys = {
  status: ["status"] as const,
  activity: ["activity"] as const,
  lists: ["lists"] as const,
  listItems: (slug: string) => ["items", "by-list", slug] as const,
  traktSettings: ["trakt", "settings"] as const,
  traktAuthStatus: ["trakt", "auth-status"] as const,
  traktLists: ["trakt", "lists"] as const,
  services: ["services"] as const,
  serviceStatuses: ["service-statuses"] as const,
  generalSettings: ["general", "settings"] as const,
  database: ["database", "stats"] as const,
  bandwidthStatus: ["bandwidth", "status"] as const,
  dashboardSummary: ["dashboard", "summary"] as const,
  /** Prefix of every range's history entry, to invalidate them together. */
  dashboardHistoryAll: ["dashboard", "history"] as const,
  dashboardHistory: (days: DashboardRange) =>
    ["dashboard", "history", days] as const,
  deletarrStatus: ["deletarr", "status"] as const,
  deletarrSettings: ["deletarr", "settings"] as const,
  deletarrResults: (type: DeletarrLibraryType) =>
    ["deletarr", "results", type] as const,
  findarrStatus: ["findarr", "status"] as const,
  findarrSettings: ["findarr", "settings"] as const,
  findarrHistory: ["findarr", "history"] as const,
  languagarrStatus: ["languagarr", "status"] as const,
  languagarrSettings: ["languagarr", "settings"] as const,
  languagarrResults: ["languagarr", "results"] as const,
  languagarrQueue: ["languagarr", "queue"] as const,
  languagarrProfiles: ["languagarr", "profiles"] as const,
  languagarrLanguages: ["languagarr", "languages"] as const,
  watchedarr: ["watchedarr"] as const,
  remindarrStatus: ["remindarr", "status"] as const,
  remindarrSettings: ["remindarr", "settings"] as const,
  remindarrTags: ["remindarr", "tags"] as const,
  remindarrSeries: ["remindarr", "series"] as const,
  remindarrResults: ["remindarr", "results"] as const,
  cleanarrStatus: ["cleanarr", "status"] as const,
  cleanarrSettings: ["cleanarr", "settings"] as const,
  cleanarrQueue: ["cleanarr", "queue"] as const,
  cleanarrHistory: ["cleanarr", "history"] as const,
  trending: (query: TrendingQuery) =>
    ["trending", query.source, query.media, query.category] as const,
  trendingSearch: (query: TrendingSearchQuery) =>
    ["trending", "search", query.source, query.media, query.query] as const,
  trendingStatus: ["trending", "status"] as const,
}
