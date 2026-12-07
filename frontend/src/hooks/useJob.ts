import { useEffect, useState } from "react";
import { api } from "../services/api";
import type { Job } from "../types";

/** Polls /jobs/{id} every 2 seconds until the job is done or failed. */
export function useJob(jobId: string | null | undefined, onFinish?: (job: Job) => void): Job | null {
  const [job, setJob] = useState<Job | null>(null);

  useEffect(() => {
    if (!jobId) {
      setJob(null);
      return;
    }
    let stopped = false;
    let timer: number | undefined;
    const poll = async () => {
      try {
        const j = await api.jobs.get(jobId);
        if (stopped) return;
        setJob(j);
        if (j.status === "done" || j.status === "failed") {
          onFinish?.(j);
          return;
        }
      } catch {
        /* transient; keep polling */
      }
      timer = window.setTimeout(poll, 2000);
    };
    poll();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId]);

  return job;
}
