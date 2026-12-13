import { describe, test, expect, beforeEach } from 'vitest';
import { renderHook } from '@testing-library/preact';
import { useFeature } from '../../src/hooks/useFeature';

describe('useFeature', () => {
  beforeEach(() => {
    window.__features = {};
  });

  test('returns false when feature is explicitly disabled', () => {
    window.__features = { 'debug.copy': false };
    const { result } = renderHook(() => useFeature('debug.copy'));
    expect(result.current).toBe(false);
  });

});
