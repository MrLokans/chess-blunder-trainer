import { useState, useEffect, useCallback } from 'preact/hooks';
import { ProgressBar } from '../feedback/ProgressBar';
import { Alert } from '../feedback/Alert';
import { Button, type ButtonVariant } from '../primitives/Button';
import type { JobState, JobStatus } from '../../types/api';

export type { JobState, JobStatus };

export interface ExternalJobStatus {
  job_id: string;
  status: JobState;
  error_message?: string;
  current?: number;
  total?: number;
}

export interface JobCardProps {
  /** Must be a stable reference: a new function refetches the status. */
  fetchStatus: () => Promise<JobStatus>;
  startJob: () => Promise<{ job_id: string }>;
  stopJob?: (jobId: string) => Promise<unknown>;
  startedMessage?: string;
  completedMessage?: string;
  failedPrefix?: string;
  onComplete?: () => void;
  textFormat?: (current: number, total: number) => string;
  externalStatus?: ExternalJobStatus;
  startLabel?: string;
  startVariant?: ButtonVariant;
  stopLabel?: string;
}

export function JobCard({
  fetchStatus,
  startJob,
  stopJob,
  startedMessage = 'Job started!',
  completedMessage = 'Job completed!',
  failedPrefix = 'Job failed: ',
  onComplete,
  textFormat,
  externalStatus,
  startLabel = 'Start',
  startVariant = 'primary',
  stopLabel = 'Stop',
}: JobCardProps) {
  const [jobId, setJobId] = useState<string | null>(null);
  const [current, setCurrent] = useState(0);
  const [total, setTotal] = useState(0);
  const [message, setMessage] = useState<{ type: 'error' | 'success'; text: string } | null>(null);
  const [loading, setLoading] = useState(true);

  const loadStatus = useCallback(async () => {
    try {
      const status = await fetchStatus();
      if (status.status === 'running' && status.job_id) {
        setJobId(status.job_id);
        setCurrent(status.progress_current ?? 0);
        setTotal(status.progress_total ?? 0);
      }
    } catch (err) {
      console.error('Failed to load job status:', err);
    } finally {
      setLoading(false);
    }
  }, [fetchStatus]);

  useEffect(() => {
    void loadStatus();
  }, [loadStatus]);

  useEffect(() => {
    if (!externalStatus) return;
    if (externalStatus.job_id !== jobId) {
      // Jobs also start without this card, e.g. one analysis per synced profile, and another
      // may still run when this one ends. Progress events (with counts) are skipped, so a
      // running job does not trigger a fetch each time.
      if (!jobId && externalStatus.current == null) void loadStatus();
      return;
    }

    if (externalStatus.status === 'completed') {
      setJobId(null);
      setMessage({ type: 'success', text: completedMessage });
      if (onComplete) onComplete();
    } else if (externalStatus.status === 'failed') {
      setJobId(null);
      setMessage({ type: 'error', text: failedPrefix + (externalStatus.error_message ?? 'Unknown error') });
    } else if (externalStatus.current != null && externalStatus.total != null) {
      setCurrent(externalStatus.current);
      setTotal(externalStatus.total);
    }
  }, [externalStatus, jobId, completedMessage, failedPrefix, onComplete, loadStatus]);

  const handleStart = useCallback(async () => {
    try {
      const data = await startJob();
      setJobId(data.job_id);
      setCurrent(0);
      setTotal(0);
      setMessage({ type: 'success', text: startedMessage });
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setMessage({ type: 'error', text: failedPrefix + msg });
    }
  }, [startJob, startedMessage, failedPrefix]);

  const handleStop = useCallback(async () => {
    if (!jobId || !stopJob) return;
    try {
      await stopJob(jobId);
      setJobId(null);
      setMessage({ type: 'success', text: 'Stopped!' });
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setMessage({ type: 'error', text: 'Failed to stop: ' + msg });
    }
  }, [jobId, stopJob]);

  if (loading) return null;

  return (
    <div class="job-card">
      <Alert type={message?.type ?? 'success'} message={message?.text ?? null} />
      {jobId ? (
        <>
          <ProgressBar current={current} total={total} textFormat={textFormat} />
          {stopJob && (
            <Button variant="danger" onClick={() => { void handleStop(); }}>
              {stopLabel}
            </Button>
          )}
        </>
      ) : (
        <Button variant={startVariant} onClick={() => { void handleStart(); }}>
          {startLabel}
        </Button>
      )}
    </div>
  );
}
