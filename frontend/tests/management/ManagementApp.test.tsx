import { describe, test, expect, vi, beforeEach } from 'vitest';
import { act, render, screen, waitFor, fireEvent } from '@testing-library/preact';
import { ManagementApp } from '../../src/management/ManagementApp';

vi.mock('../../src/shared/api', async (importActual) => {
  const actual = await importActual<typeof import('../../src/shared/api')>();
  return {
  ApiError: actual.ApiError,
  client: {
    system: {
      engineStatus: vi.fn().mockResolvedValue({ available: true, name: 'Stockfish 16', path: '/usr/bin/stockfish' }),
    },
    stats: {
      gameBreakdown: vi.fn().mockResolvedValue({
        items: [{ source: 'lichess', username: 'library-user', total_games: 12, analyzed_games: 10, pending_games: 2 }],
      }),
    },
    profiles: {
      list: vi.fn().mockResolvedValue({ profiles: [] }),
      sync: vi.fn().mockResolvedValue({ job_id: 'sync-job-1' }),
    },
    analysis: {
      status: vi.fn().mockResolvedValue({ status: 'idle' }),
      start: vi.fn().mockResolvedValue({ job_id: 'analysis-job-1' }),
      stop: vi.fn().mockResolvedValue({}),
    },
    backfill: {
      phasesStatus: vi.fn().mockResolvedValue({ status: 'idle' }),
      startPhases: vi.fn().mockResolvedValue({ job_id: 'phases-job-1' }),
      ecoStatus: vi.fn().mockResolvedValue({ status: 'idle' }),
      startEco: vi.fn().mockResolvedValue({ job_id: 'eco-job-1' }),
      trapsStatus: vi.fn().mockResolvedValue({ status: 'idle' }),
      startTraps: vi.fn().mockResolvedValue({ job_id: 'traps-job-1' }),
    },
    data: {
      deleteAll: vi.fn().mockResolvedValue({ job_id: 'delete-job-1' }),
      deleteStatus: vi.fn().mockResolvedValue({ status: 'idle' }),
    },
  },
  };
});

const ws = vi.hoisted(() => {
  const handlers = new Map<string, (data: unknown) => void>();
  return {
    handlers,
    on: (type: string, handler: (data: unknown) => void) => {
      handlers.set(type, handler);
      return () => { handlers.delete(type); };
    },
  };
});

vi.mock('../../src/hooks/useWebSocket', () => ({
  useWebSocket: () => ({ on: ws.on }),
}));

function emit(type: string, data: unknown): Promise<void> {
  return act(() => { ws.handlers.get(type)?.(data); });
}

vi.mock('../../src/shared/debounce', () => ({
  debounce: (fn: (...args: unknown[]) => unknown) => fn,
}));

import { client } from '../../src/shared/api';
import { ALL_STORAGE_KEYS } from '../../src/shared/storage-keys';

describe('ManagementApp', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal('htmx', { process: vi.fn(), trigger: vi.fn() });
    vi.stubGlobal('confirm', vi.fn().mockReturnValue(true));
  });

  test('lists the game library by source', async () => {
    render(<ManagementApp demoMode={false} />);
    await waitFor(() => {
      expect(screen.getByText('library-user')).toBeDefined();
    });
    expect(screen.getByText(t('dashboard.chart.game_breakdown'))).toBeDefined();
  });

  describe('Engine status', () => {
    test('renders engine available status after loading', async () => {
      render(<ManagementApp demoMode={false} />);
      await waitFor(() => {
        expect(screen.getByText(t('management.engine.available'))).toBeDefined();
      });
    });

    test('renders engine name and path', async () => {
      render(<ManagementApp demoMode={false} />);
      await waitFor(() => {
        expect(screen.getByText('Stockfish 16')).toBeDefined();
        expect(screen.getByText('/usr/bin/stockfish')).toBeDefined();
      });
    });

    test('renders engine unavailable status when not available', async () => {
      vi.mocked(client.system.engineStatus).mockResolvedValueOnce({ available: false, path: '/missing/stockfish' });
      render(<ManagementApp demoMode={false} />);
      await waitFor(() => {
        expect(screen.getByText(t('management.engine.unavailable'))).toBeDefined();
      });
    });

    test('renders error in an Alert when engine status fails to load', async () => {
      vi.mocked(client.system.engineStatus).mockRejectedValueOnce(new Error('connection refused'));
      const { container } = render(<ManagementApp demoMode={false} />);
      await waitFor(() => {
        const alert = container.querySelector('.alert.alert-error');
        expect(alert).not.toBeNull();
        expect(alert?.textContent).toContain('connection refused');
      });
    });
  });

  describe('Update games section', () => {
    test('shows empty state when there are no tracked profiles', async () => {
      render(<ManagementApp demoMode={false} />);
      await waitFor(() => {
        expect(screen.getByText(t('management.update.empty_title'))).toBeDefined();
      });
    });

    test('renders the Update games button when profiles are loaded', async () => {
      vi.mocked(client.profiles.list).mockResolvedValueOnce({
        profiles: [
          {
            id: 1,
            platform: 'lichess',
            username: 'magnus',
            is_primary: true,
            created_at: '2026-04-01T00:00:00Z',
            last_validated_at: null,
            preferences: { auto_sync_enabled: true, sync_max_games: null },
            stats: [],
            last_game_sync_at: null,
            last_stats_sync_at: null,
          },
        ],
      });
      render(<ManagementApp demoMode={false} />);
      await waitFor(() => {
        expect(screen.getByRole('button', { name: t('management.update.button') })).toBeDefined();
      });
    });

    test('disables Update games button in demo mode', async () => {
      vi.mocked(client.profiles.list).mockResolvedValueOnce({
        profiles: [
          {
            id: 1,
            platform: 'lichess',
            username: 'magnus',
            is_primary: true,
            created_at: '2026-04-01T00:00:00Z',
            last_validated_at: null,
            preferences: { auto_sync_enabled: true, sync_max_games: null },
            stats: [],
            last_game_sync_at: null,
            last_stats_sync_at: null,
          },
        ],
      });
      render(<ManagementApp demoMode={true} />);
      const button = await screen.findByRole('button', { name: t('management.update.button') });
      expect((button as HTMLButtonElement).disabled).toBe(true);
    });

    test('fans out one sync request per profile on click', async () => {
      vi.mocked(client.profiles.list).mockResolvedValueOnce({
        profiles: [
          {
            id: 1,
            platform: 'lichess',
            username: 'alice',
            is_primary: true,
            created_at: '2026-04-01T00:00:00Z',
            last_validated_at: null,
            preferences: { auto_sync_enabled: true, sync_max_games: null },
            stats: [],
            last_game_sync_at: null,
            last_stats_sync_at: null,
          },
          {
            id: 2,
            platform: 'chesscom',
            username: 'alice',
            is_primary: false,
            created_at: '2026-04-01T00:00:00Z',
            last_validated_at: null,
            preferences: { auto_sync_enabled: true, sync_max_games: null },
            stats: [],
            last_game_sync_at: null,
            last_stats_sync_at: null,
          },
        ],
      });
      render(<ManagementApp demoMode={false} />);
      const button = await screen.findByRole('button', { name: t('management.update.button') });
      fireEvent.click(button);
      await waitFor(() => {
        expect(client.profiles.sync).toHaveBeenCalledTimes(2);
      });
      expect(client.profiles.sync).toHaveBeenCalledWith(1);
      expect(client.profiles.sync).toHaveBeenCalledWith(2);
    });
  });

  describe('Job cards', () => {
    test('renders analysis job card when not in demo mode', async () => {
      render(<ManagementApp demoMode={false} />);
      await waitFor(() => {
        expect(client.analysis.status).toHaveBeenCalled();
      });
    });

    test('does not call analysis status in demo mode', async () => {
      render(<ManagementApp demoMode={true} />);
      await waitFor(() => {
        expect(screen.getByText(t('management.analysis.title'))).toBeDefined();
      });
      expect(client.analysis.status).not.toHaveBeenCalled();
    });

    test('renders backfill phases job card', async () => {
      render(<ManagementApp demoMode={false} />);
      await waitFor(() => {
        expect(client.backfill.phasesStatus).toHaveBeenCalled();
      });
    });

    test('renders eco backfill job card', async () => {
      render(<ManagementApp demoMode={false} />);
      await waitFor(() => {
        expect(client.backfill.ecoStatus).toHaveBeenCalled();
      });
    });

    test('renders traps backfill job card', async () => {
      render(<ManagementApp demoMode={false} />);
      await waitFor(() => {
        expect(client.backfill.trapsStatus).toHaveBeenCalled();
      });
    });
  });

  describe('Live job updates', () => {
    async function startPhases(): Promise<void> {
      render(<ManagementApp demoMode={false} />);
      fireEvent.click(await screen.findByRole('button', { name: t('management.backfill_phases.start') }));
      await screen.findByText(t('management.backfill_phases.started'));
    }

    test('shows progress and completion of a started job', async () => {
      await startPhases();
      await emit('job.progress_updated', { job_id: 'phases-job-1', current: 3, total: 12 });
      expect(await screen.findByText(/3\/12/)).toBeDefined();

      await emit('job.status_changed', { job_id: 'phases-job-1', status: 'completed', error_message: null });
      expect(await screen.findByText(t('management.backfill_phases.completed'))).toBeDefined();
      expect(screen.getByRole('button', { name: t('management.backfill_phases.start') })).toBeDefined();
    });

    test('ignores events of other jobs', async () => {
      await startPhases();
      vi.mocked(client.backfill.phasesStatus).mockClear();
      await emit('job.progress_updated', { job_id: 'other-job', current: 1, total: 2 });
      await emit('job.status_changed', { job_id: 'other-job', status: 'completed', error_message: null });
      expect(client.backfill.phasesStatus).not.toHaveBeenCalled();
      expect(screen.queryByText(t('management.backfill_phases.completed'))).toBeNull();
    });

    test('picks up a job that was started elsewhere', async () => {
      render(<ManagementApp demoMode={false} />);
      await screen.findByRole('button', { name: t('management.analysis.start') });
      vi.mocked(client.analysis.status).mockResolvedValueOnce({
        status: 'running', job_id: 'auto-job', progress_current: 5, progress_total: 9,
      });
      await emit('job.status_changed', { job_id: 'auto-job', status: 'running', error_message: null });
      expect(await screen.findByText(/5\/9/)).toBeDefined();
    });

    test('switches to a second running job when the first one completes', async () => {
      const running = (job_id: string, current: number) => ({
        status: 'running' as const, job_id, progress_current: current, progress_total: 9,
      });
      vi.mocked(client.analysis.status).mockResolvedValueOnce(running('job-a', 4));
      render(<ManagementApp demoMode={false} />);
      await screen.findByText(/4\/9/);

      await emit('job.status_changed', { job_id: 'job-b', status: 'running', error_message: null });
      vi.mocked(client.analysis.status).mockResolvedValueOnce(running('job-b', 6));
      await emit('job.status_changed', { job_id: 'job-a', status: 'completed', error_message: null });
      expect(await screen.findByText(/6\/9/)).toBeDefined();
    });

    test('completes a job whose events all arrive before the start response', async () => {
      let respond: (value: { job_id: string }) => void = () => {};
      vi.mocked(client.backfill.startPhases).mockReturnValueOnce(new Promise(resolve => { respond = resolve; }));
      render(<ManagementApp demoMode={false} />);
      fireEvent.click(await screen.findByRole('button', { name: t('management.backfill_phases.start') }));

      await emit('job.status_changed', { job_id: 'fast-job', status: 'completed', error_message: null });
      await emit('job.progress_updated', { job_id: 'fast-job', current: 1, total: 2 });
      await act(() => { respond({ job_id: 'fast-job' }); });

      expect(await screen.findByText(t('management.backfill_phases.completed'))).toBeDefined();
    });
  });

  describe('Danger zone', () => {
    test('clears app storage and reloads once all data is deleted', async () => {
      const reload = vi.fn();
      const realLocation = window.location;
      vi.stubGlobal('location', { reload });
      const [storageKey] = ALL_STORAGE_KEYS;
      localStorage.setItem(storageKey, 'x');
      render(<ManagementApp demoMode={false} />);
      fireEvent.click(await screen.findByRole('button', { name: t('management.danger.button') }));
      await screen.findByText(t('management.danger.started'));

      vi.useFakeTimers();
      try {
        await emit('job.status_changed', { job_id: 'delete-job-1', status: 'completed', error_message: null });
        expect(screen.getByText(t('management.danger.completed'))).toBeDefined();
        expect(localStorage.getItem(storageKey)).toBeNull();
        vi.advanceTimersByTime(2000);
        expect(reload).toHaveBeenCalledOnce();
      } finally {
        vi.useRealTimers();
        vi.stubGlobal('location', realLocation);
      }
    });

    test('renders delete all button when not in demo mode', async () => {
      render(<ManagementApp demoMode={false} />);
      await waitFor(() => {
        expect(screen.getByRole('button', { name: t('management.danger.button') })).toBeDefined();
      });
    });

    test('hides danger section in demo mode', async () => {
      render(<ManagementApp demoMode={true} />);
      await waitFor(() => {
        expect(screen.queryByRole('button', { name: t('management.danger.button') })).toBeNull();
      });
    });

    test('shows confirmation dialogs before deleting all data', async () => {
      render(<ManagementApp demoMode={false} />);
      await waitFor(() => {
        expect(screen.getByRole('button', { name: t('management.danger.button') })).toBeDefined();
      });
      fireEvent.click(screen.getByRole('button', { name: t('management.danger.button') }));
      expect(window.confirm).toHaveBeenCalledTimes(2);
      expect(window.confirm).toHaveBeenCalledWith(t('management.danger.confirm1'));
      expect(window.confirm).toHaveBeenCalledWith(t('management.danger.confirm2'));
    });

    test('does not proceed when user cancels first confirmation', async () => {
      vi.stubGlobal('confirm', vi.fn().mockReturnValue(false));
      render(<ManagementApp demoMode={false} />);
      await waitFor(() => {
        expect(screen.getByRole('button', { name: t('management.danger.button') })).toBeDefined();
      });
      fireEvent.click(screen.getByRole('button', { name: t('management.danger.button') }));
      expect(window.confirm).toHaveBeenCalledTimes(1);
    });
  });

  describe('Profile list for Update games panel', () => {
    test('loads the profile list on mount', async () => {
      render(<ManagementApp demoMode={false} />);
      await waitFor(() => {
        expect(client.profiles.list).toHaveBeenCalled();
      });
    });
  });
});
