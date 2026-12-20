import {
  BellIcon,
  EyeIcon,
  BrushCleaningIcon,
  GaugeIcon,
  LanguagesIcon,
  LayoutDashboardIcon,
  ListChecksIcon,
  SearchIcon,
  SettingsIcon,
  Trash2Icon,
  TrendingUpIcon,
  type LucideIcon,
} from "lucide-react"

/** The count a navigation entry can carry as a badge. */
export type NavBadgeSource = "remindarr" | "watchedarr"

/** A single primary navigation entry. */
export interface NavItem {
  /** User-facing label. */
  title: string
  /** Client-side route path. */
  to: string
  /** Icon rendered beside the label. */
  icon: LucideIcon
  /** Short description used for tooltips and accessibility. */
  description: string
  /** Optional count badge shown beside the label (over the icon when collapsed). */
  badge?: NavBadgeSource
}

/**
 * Primary navigation, driven entirely by this array. Adding a new menu later is
 * a matter of adding an entry here (and a matching route in `App.tsx`).
 */
export const NAV_ITEMS: ReadonlyArray<NavItem> = [
  {
    title: "Dashboard",
    to: "/",
    icon: LayoutDashboardIcon,
    description: "Statistics, trends and health for every app",
  },
  {
    title: "Trending",
    to: "/trending",
    icon: TrendingUpIcon,
    description: "Trending and popular movies and shows to add to a Trakt list",
  },
  {
    title: "List-Syncarr",
    to: "/list-syncarr",
    icon: ListChecksIcon,
    description: "Synced Trakt lists and their mirrored items",
  },
  {
    title: "Bandwidth-Controllarr",
    to: "/bandwidth-controllarr",
    icon: GaugeIcon,
    description: "Pause Usenet while torrents download",
  },
  {
    title: "Findarr",
    to: "/findarr",
    icon: SearchIcon,
    description: "Search missing and upgradeable Sonarr/Radarr media",
  },
  {
    title: "Cleanarr",
    to: "/cleanarr",
    icon: BrushCleaningIcon,
    description: "Clear stuck and failed downloads from Sonarr/Radarr queues",
  },
  {
    title: "Deletarr",
    to: "/deletarr",
    icon: Trash2Icon,
    description: "Review and delete junk files from media libraries",
  },
  {
    title: "Languagarr",
    to: "/languagarr",
    icon: LanguagesIcon,
    description: "Find anime missing your audio language and replace it",
  },
  {
    title: "Remindarr",
    to: "/remindarr",
    icon: BellIcon,
    description: "Unwatched episodes from your selected Sonarr tags",
    badge: "remindarr",
  },
  {
    title: "Watchedarr",
    to: "/watchedarr",
    icon: EyeIcon,
    description: "Organize watched movies from Radarr’s New folders",
    badge: "watchedarr",
  },
  {
    title: "Settings",
    to: "/settings",
    icon: SettingsIcon,
    description: "Connect Trakt and choose which lists to sync",
  },
]
