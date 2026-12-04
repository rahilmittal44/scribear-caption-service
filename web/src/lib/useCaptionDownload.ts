import { useMutation } from "@tanstack/react-query";
import { useRef } from "react";

import { ApiError, downloadCaptions } from "./api";
import { HTTP_STATUS } from "./httpStatus";

export type DownloadState = "idle" | "busy" | "expired" | "error";

/** Download a job's captions. A 409 means the job finished but its file is gone. */
export function useCaptionDownload(jobId: string, token: string | null) {
  // TanStack updates isPending on its next tick, so a double click would
  // otherwise fetch and save the file twice.
  const started = useRef(false);
  const mutation = useMutation({
    mutationFn: () => downloadCaptions(jobId, token),
    onSettled: () => {
      started.current = false;
    },
  });

  let state: DownloadState = "idle";
  if (mutation.isPending) state = "busy";
  else if (mutation.error instanceof ApiError && mutation.error.status === HTTP_STATUS.CONFLICT) {
    state = "expired";
  } else if (mutation.isError) state = "error";

  const start = () => {
    if (started.current) return;
    started.current = true;
    mutation.mutate();
  };
  return { state, start };
}
