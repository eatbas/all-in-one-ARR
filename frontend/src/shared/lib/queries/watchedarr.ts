import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import type { MoveRequest, WatchedQueue } from "@/shared/lib/generated"
import { postJson, request } from "@/shared/lib/api/client"
import { queryKeys } from "@/shared/lib/queries/keys"

const url = "/api/watchedarr"
const queryKey = queryKeys.watchedarr

export function useWatchedarr() {
  return useQuery({
    queryKey,
    queryFn: () => request<WatchedQueue>(url),
    staleTime: 30000,
    retry: false,
    refetchInterval: (query) => {
      const history = query.state.data?.history
      if (history?.some((h) => h.status === "Pending")) return 5000
      return history?.some((h) => h.plex === "Waiting for Plex") ? 16000 : 60000
    },
  })
}

export function useWatchedarrBadgeCount() {
  const { data, isError } = useWatchedarr()
  return isError ? null : data?.movies.length || null
}

export function useWatchedarrAction() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: MoveRequest | null) =>
      body
        ? postJson<WatchedQueue>(url + "/move", body)
        : postJson<WatchedQueue>(url + "/refresh", {}),
    onSuccess: async (data) => {
      await client.cancelQueries({ queryKey })
      client.setQueryData(queryKey, data)
    },
    onError: () => client.invalidateQueries({ queryKey }),
    retry: false,
  })
}
