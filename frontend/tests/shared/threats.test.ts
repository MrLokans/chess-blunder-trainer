import { describe, it, expect } from 'vitest';
import { loadChessGlobal } from '../helpers/chess';
import { buildThreatHighlights } from '../../src/shared/threats';

loadChessGlobal();

describe('buildThreatHighlights', () => {
  it('returns empty map when showThreats is false', () => {
    const game = new Chess();
    expect(buildThreatHighlights(game, false).size).toBe(0);
  });

  it('returns empty map when game is null', () => {
    expect(buildThreatHighlights(null, true).size).toBe(0);
  });

  it('returns empty map for starting position (no hanging pieces)', () => {
    const game = new Chess();
    const result = buildThreatHighlights(game, true);
    expect(result.size).toBe(0);
  });

  it('detects a hanging piece', () => {
    const game = new Chess('rnbqkb1r/ppp2ppp/3p4/4N3/8/8/PPPPPPPP/RNBQKB1R b KQkq - 0 3');
    const result = buildThreatHighlights(game, true);
    expect(result.has('e5')).toBe(true);
    expect(result.get('e5')).toBe('highlight-hanging');
  });

  it('does not flag defended pieces as hanging', () => {
    // The g4 bishop attacks the f3 knight, which the e2 and g2 pawns defend.
    const game = new Chess('rn1qkbnr/ppp1pppp/8/3p4/6b1/5N2/PPPPPPPP/RNBQKB1R b KQkq - 0 1');
    const result = buildThreatHighlights(game, true);
    expect(result.has('f3')).toBe(false);
  });

  it('detects king in check', () => {
    const game = new Chess('4k3/8/8/8/8/8/8/4RK2 b - - 0 1');
    const result = buildThreatHighlights(game, true);
    expect(result.has('e8')).toBe(true);
    expect(result.get('e8')).toBe('highlight-king-danger');
  });

  it('detects checkable king (a check is available)', () => {
    const game = new Chess('7k/8/8/8/8/8/R7/4K3 w - - 0 1');
    const result = buildThreatHighlights(game, true);
    expect(result.has('h8')).toBe(true);
    expect(result.get('h8')).toBe('highlight-checking');
  });
});
