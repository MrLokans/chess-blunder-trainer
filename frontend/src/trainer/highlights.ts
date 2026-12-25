import type { PuzzleData } from './context';
import type { HighlightMap } from '../shared/highlights';

interface GameLike {
  fen(): string;
}

export function buildBlunderHighlight(puzzle: PuzzleData | null): HighlightMap {
  if (!puzzle || !puzzle.blunder_uci || puzzle.blunder_uci.length < 4) return new Map();
  const from = puzzle.blunder_uci.slice(0, 2);
  const to = puzzle.blunder_uci.slice(2, 4);
  return new Map([[from, 'highlight-blunder'], [to, 'highlight-blunder']]);
}

export function buildBestMoveHighlight(puzzle: PuzzleData | null): HighlightMap {
  if (!puzzle || !puzzle.best_move_uci || puzzle.best_move_uci.length < 4) return new Map();
  const from = puzzle.best_move_uci.slice(0, 2);
  const to = puzzle.best_move_uci.slice(2, 4);
  return new Map([[from, 'highlight-best'], [to, 'highlight-best']]);
}

export function buildUserMoveHighlight(uci: string | null): HighlightMap {
  if (!uci || uci.length < 4) return new Map();
  const from = uci.slice(0, 2);
  const to = uci.slice(2, 4);
  return new Map([[from, 'highlight-user'], [to, 'highlight-user']]);
}

export function buildTacticalHighlights(puzzle: PuzzleData | null, game: GameLike | null): HighlightMap {
  const highlights: HighlightMap = new Map();
  if (!puzzle || !game || game.fen() !== puzzle.fen) return highlights;
  puzzle.tactical_squares?.forEach((square, i) => {
    highlights.set(square, i === 0 ? 'highlight-tactic-primary' : 'highlight-tactic-secondary');
  });
  return highlights;
}
