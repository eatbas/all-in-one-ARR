import { Fragment, useState } from "react"
import { ChevronRightIcon } from "lucide-react"

import { Button } from "@/shared/components/ui/button"
import { Checkbox } from "@/shared/components/ui/checkbox"
import { TagSeriesPanel } from "@/features/remindarr/components/tag-series-panel"
import { tagLabel } from "@/features/remindarr/labels"
import {
  distinctTagCount,
  tagState,
  toggleTag,
  type Selection,
  type TagState,
} from "@/features/remindarr/selection"
import {
  REMINDARR_MAX_TAGS,
  type RemindarrSeriesPick,
  type RemindarrTag,
} from "@/shared/lib/api"
import { useRemindarrSeries, useRemindarrTags } from "@/shared/lib/queries"
import { cn } from "@/shared/lib/utils"

interface TagChecklistProps {
  /** Fully selected tag ids (the draft, not the saved settings). */
  tagIds: number[]
  /** Partly selected tags (the draft). */
  picks: RemindarrSeriesPick[]
  onChange: (next: Selection) => void
  disabled: boolean
}

/** One tag row: its id, label and an optional warning. */
interface TagOption {
  id: number
  label: string
  /** Warning beside the label, e.g. for a saved tag Sonarr no longer has. */
  warning?: string
}

/** The Radix checkbox value for a tag state. */
const CHECKED: Readonly<Record<TagState, boolean | "indeterminate">> = {
  full: true,
  partial: "indeterminate",
  none: false,
}

/**
 * Sonarr's tags first (in Sonarr's label order), then any selected id Sonarr
 * did not report (fully or partly selected), labelled "tag <id>". Keeping a
 * stale tag visible lets the user uncheck it. It is flagged "not in Sonarr"
 * only once Sonarr has answered (`sonarrTags` defined), never while the tags
 * load or fail to load.
 */
function tagOptions(
  sonarrTags: RemindarrTag[] | undefined,
  selection: Selection,
): TagOption[] {
  const known = new Set((sonarrTags ?? []).map((tag) => tag.id))
  const warning = sonarrTags ? "not in Sonarr" : undefined
  const selected = [
    ...selection.tagIds,
    ...selection.picks.map((pick) => pick.tag_id),
  ]
  return [
    ...(sonarrTags ?? []).map((tag) => ({ id: tag.id, label: tag.label })),
    ...selected
      .filter((tagId) => !known.has(tagId))
      .map((tagId) => ({
        id: tagId,
        label: tagLabel(tagId, undefined),
        warning,
      })),
  ]
}

/** Status line under the checklist: loading, load failure, or no tags. */
function tagsNotice(
  isLoading: boolean,
  error: Error | null,
  sonarrCount: number,
): string | null {
  if (isLoading) return "Loading Sonarr tags…"
  if (error) return `Could not load Sonarr tags: ${error.message}`
  if (sonarrCount === 0) return "Sonarr reported no tags."
  return null
}

/** `expanded` with `tagId` opened or closed. */
function toggled(expanded: ReadonlySet<number>, tagId: number): Set<number> {
  const next = new Set(expanded)
  if (next.has(tagId)) next.delete(tagId)
  else next.add(tagId)
  return next
}

/**
 * Checklist of Sonarr tags whose series Remindarr tracks. Options come live
 * from Sonarr. Each tag's checkbox is checked (every series, including ones
 * tagged later), indeterminate (only picked series) or unchecked; its chevron
 * expands a full-width panel listing the tag's series. Sonarr's series are
 * fetched once, when a tag is first expanded. At most
 * {@link REMINDARR_MAX_TAGS} tags (full plus partial) can be selected,
 * matching the API limit.
 */
export function TagChecklist({
  tagIds,
  picks,
  onChange,
  disabled,
}: TagChecklistProps) {
  const [expanded, setExpanded] = useState<ReadonlySet<number>>(new Set())
  const tags = useRemindarrTags()
  const series = useRemindarrSeries({ enabled: expanded.size > 0 })
  const selection: Selection = { tagIds, picks }
  const options = tagOptions(tags.data, selection)
  const atTagLimit = distinctTagCount(selection) >= REMINDARR_MAX_TAGS
  const notice = tagsNotice(tags.isLoading, tags.error, tags.data?.length ?? 0)
  const labelId = "remindarr-tag-label"

  return (
    <div role="group" aria-labelledby={labelId} className="grid gap-2">
      <span id={labelId} className="text-sm font-medium">
        Sonarr tags to track
      </span>
      {options.length > 0 && (
        <ul className="grid gap-2 rounded-md border p-3 sm:grid-cols-2">
          {options.map((option) => {
            const state = tagState(option.id, selection)
            const optionId = `remindarr-tag-${option.id}`
            const panelId = `${optionId}-series`
            const isOpen = expanded.has(option.id)
            return (
              <Fragment key={option.id}>
                <li className="flex items-center gap-2">
                  <Checkbox
                    id={optionId}
                    checked={CHECKED[state]}
                    onCheckedChange={() =>
                      onChange(toggleTag(option.id, selection))
                    }
                    disabled={disabled || (state === "none" && atTagLimit)}
                  />
                  <label htmlFor={optionId} className="text-sm">
                    {option.label}
                    {option.warning && (
                      <span className="ml-1.5 text-xs text-destructive">
                        ({option.warning})
                      </span>
                    )}
                  </label>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-xs"
                    aria-expanded={isOpen}
                    aria-controls={isOpen ? panelId : undefined}
                    aria-label={`Show series for ${option.label}`}
                    className="text-muted-foreground aria-expanded:text-foreground"
                    onClick={() =>
                      setExpanded((current) => toggled(current, option.id))
                    }
                  >
                    <ChevronRightIcon
                      className={cn(
                        "size-3.5 transition-transform",
                        isOpen && "rotate-90",
                      )}
                    />
                  </Button>
                </li>
                {isOpen && (
                  <li id={panelId} className="sm:col-span-2">
                    <TagSeriesPanel
                      tagId={option.id}
                      tagLabel={option.label}
                      series={series.data}
                      error={series.error}
                      selection={selection}
                      onChange={onChange}
                      disabled={disabled}
                      atTagLimit={atTagLimit}
                    />
                  </li>
                )}
              </Fragment>
            )
          })}
        </ul>
      )}
      {notice && <p className="text-xs text-muted-foreground">{notice}</p>}
      <p className="text-xs text-muted-foreground">
        Series carrying any checked tag are tracked. A tag marked “not in
        Sonarr” matches no series until you uncheck it. Expand a tag to track
        only some of its series.
      </p>
    </div>
  )
}
