# Clean-up notes

What clean-ups left for you to decide, and faults they noticed on the way. To answer, write in the **Answer** column: `keep` leaves the item alone for good, `remove` lets the next clean-up plan its removal, and anything else describes the work you want instead. Clean-ups never fill in that column.

| Found | File and symbol | What is open | Answer |
| --- | --- | --- | --- |
| 2026-12-28 | `backend/core/service_registry.py`: `ServiceDescriptor.default_url` | Only tests read this field; the TMDB, OMDb and Telegram clients each hold their own base URL. Remove it, or keep it as a description of the services? | |
| 2026-12-28 | `backend/core/db_schema.py`: `idx_items_tmdb`, `idx_items_tvdb` | No query uses these two indexes since the TMDB and TVDB look-ups were removed. Removing them only from the schema would leave them in existing databases. | |
| 2026-12-28 | `backend/core/settings_store.py` | Security-related: the clean-up plan of 2026-12-28 has the details. | |
| 2026-12-28 | `backend/modules/bandwidth_controllarr/control.py`: `_STATE.sab_paused` | Fault: each check resumes a paused SABnzbd even when the loop did not pause it, also while bandwidth control is off, so a pause set in SABnzbd itself does not last. The flag that records the loop's own pauses is never read. | |
| 2026-12-28 | `frontend/src/shared/lib/api/languagarr.ts`: `LANGUAGARR_MAX_ENQUEUE` | Fault: the Review tab does not apply this limit, so **Queue search** with more than 500 selected files is refused by the server. The constant is unused. | |
| 2026-12-28 | `backend/core/config.py`: `Settings.TZ` | Fault: the documented default `Europe/Istanbul` only appears in the start-up log. Without a `TZ` environment variable the scheduler uses the system time zone, and a `TZ` that is only in `.env` has no effect outside Docker. | |
| 2026-12-28 | `frontend/src/features/watchedarr/Watchedarr.tsx`, `MoveDialog.tsx` and `frontend/src/shared/lib/queries/watchedarr.ts` | Fault: `npm run test:cov` fails its 100% gate (99.74% of statements) because parts of these files have no test. | |
| 2027-01-02 | `frontend/components.json`: `aliases` | Fault: the aliases point to `@/components`, `@/lib` and `@/hooks`, which do not exist; the code lives under `src/shared`. The `npx shadcn add` command from the README therefore puts a new component in `src/components/ui`, apart from the others. | |
