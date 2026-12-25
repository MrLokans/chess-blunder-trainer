import { describe, test, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/preact';
import { ActivityHeatmap } from '../../src/dashboard/ActivityHeatmap';
import { client } from '../../src/shared/api';

vi.mock('../../src/shared/api', () => ({
  client: { stats: { activityHeatmap: vi.fn() } },
}));

const heatmapMock = vi.mocked(client.stats.activityHeatmap);

function dailyCounts(totals: Record<string, number>) {
  return Object.fromEntries(
    Object.entries(totals).map(([day, total]) => [day, { total, correct: total - 1, incorrect: 1 }]),
  );
}

async function renderHeatmap(): Promise<(day: string) => Element | null> {
  const { container } = render(<ActivityHeatmap />);
  await waitFor(() => { expect(container.querySelector('.heatmap-grid')).not.toBeNull(); });
  return day => container.querySelector(`[data-date="${day}"]`);
}

describe('ActivityHeatmap', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'], now: new Date('2025-06-15T12:00:00Z') });
    heatmapMock.mockResolvedValue({
      daily_counts: dailyCounts({
        '2025-03-01': 1, '2025-03-02': 4, '2025-03-03': 5, '2025-03-04': 9,
        '2025-03-05': 10, '2025-03-06': 19, '2025-03-07': 20,
      }),
      total_days: 7,
      total_attempts: 68,
    });
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.useRealTimers();
  });

  test('shows loading placeholder initially', () => {
    render(<ActivityHeatmap />);
    expect(screen.getByText(t('dashboard.chart.loading_activity'))).toBeDefined();
  });

  test.each([
    ['2025-02-28', 0], ['2025-03-01', 1], ['2025-03-02', 1], ['2025-03-03', 2], ['2025-03-04', 2],
    ['2025-03-05', 3], ['2025-03-06', 3], ['2025-03-07', 4],
  ])('colours %s with level %i', async (day, level) => {
    const cell = await renderHeatmap();
    expect(cell(day)?.classList.contains(`level-${String(level)}`)).toBe(true);
  });

  test.each(['Pacific/Kiritimati', 'Europe/Warsaw', 'UTC', 'America/Los_Angeles'])(
    'puts every day on its own weekday row in %s',
    async (timeZone) => {
      vi.stubEnv('TZ', timeZone);
      const cell = await renderHeatmap();
      const saturday = cell('2025-03-01');
      expect(Array.from(saturday?.parentElement?.children ?? []).indexOf(saturday as Element)).toBe(6);
      expect(saturday?.getAttribute('data-total')).toBe('1');
      // The year grid runs from the Sunday before 1 January to the Saturday after 31 December.
      expect(document.querySelector('.heatmap-grid .heatmap-cell')?.getAttribute('data-date')).toBe('2024-12-29');
      expect(cell('2026-01-03')).not.toBeNull();
      expect(cell('2026-01-04')).toBeNull();
    },
  );

  test('marks only days after today as future', async () => {
    const cell = await renderHeatmap();
    expect(cell('2025-06-15')?.classList.contains('future')).toBe(false);
    expect(cell('2025-06-16')?.classList.contains('future')).toBe(true);
  });

  test('renders three day-of-week labels', async () => {
    await renderHeatmap();
    const labels = [...document.querySelectorAll('.heatmap-days-labels span')].map(el => el.textContent);
    expect(labels).toEqual(['common.day.mon', 'common.day.wed', 'common.day.fri']);
  });

  test('summarises attempts and active days', async () => {
    await renderHeatmap();
    expect(screen.getByText(t('heatmap.total', { count: 68 }))).toBeDefined();
    expect(screen.getByText(t('heatmap.days', { count: 7 }))).toBeDefined();
  });

  test('handles API error gracefully', async () => {
    heatmapMock.mockRejectedValue(new Error('Network error'));
    render(<ActivityHeatmap />);
    await waitFor(() => {
      expect(screen.getByText(t('heatmap.error'))).toBeDefined();
    });
  });
});
