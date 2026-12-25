import { describe, test, expect, beforeEach } from 'vitest';
import { loadFromStorage } from '../../src/shared/load-from-storage';

describe('loadFromStorage', () => {
  const defaults = ['bullet', 'blitz'];

  beforeEach(() => {
    localStorage.clear();
  });

  test('returns the defaults when nothing is stored', () => {
    expect(loadFromStorage('test-filters', defaults)).toEqual(defaults);
  });

  test('returns the stored values', () => {
    localStorage.setItem('test-filters', JSON.stringify(['blitz']));
    expect(loadFromStorage('test-filters', defaults)).toEqual(['blitz']);
  });

  test.each(['not-json{{{', JSON.stringify({ not: 'array' })])('falls back to the defaults on %s', (stored) => {
    localStorage.setItem('test-filters', stored);
    expect(loadFromStorage('test-filters', defaults)).toEqual(defaults);
  });
});
