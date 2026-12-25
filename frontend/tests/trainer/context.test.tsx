import { describe, it, expect } from 'vitest';
import { trainerReducer, initialState, type TrainerAction, type TrainerState } from '../../src/trainer/context';

const PUZZLE = {
  game_id: 'abc', fen: 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1',
  ply: 10, blunder_uci: 'e2e4', blunder_san: 'e4', best_move_uci: 'd2d4',
  best_move_san: 'd4', best_line: ['d4', 'Nf6'], refutation_line: [], player_color: 'white' as const,
  eval_before: 50, eval_after: -200, eval_before_display: '+0.5',
  eval_after_display: '-2.0', cp_loss: 250, game_phase: 'middlegame',
  tactical_pattern: null, tactical_reason: null, tactical_squares: [],
  explanation_blunder: null, explanation_best: null, game_url: null,
  difficulty: 'medium', pre_move_uci: null, pre_move_fen: null, best_move_eval: 60,
};

const WITH_PRE_MOVE = {
  ...PUZZLE,
  pre_move_uci: 'e7e5',
  pre_move_fen: 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR b KQkq - 0 1',
};

const DIRTY = {
  ...initialState,
  puzzle: WITH_PRE_MOVE, submitted: true, bestRevealed: true, moveHistory: ['e4'],
  linePositions: [{ fen: 'some-fen', moveHistory: ['e4'] }], lineViewIndex: 0,
  animating: true, preMoveAnimating: true, loading: true, feedbackType: 'correct' as const,
  resultVisible: true, error: 'failed', emptyState: 'analyzing' as const,
};

const CLEARED = {
  submitted: false, bestRevealed: false, moveHistory: [], linePositions: [], lineViewIndex: -1,
  animating: false, preMoveAnimating: false, feedbackType: null, resultVisible: false,
  error: null, emptyState: null,
};

const FEN = 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1';

const SETTERS: Array<[TrainerAction, Partial<TrainerState>]> = [
  [{ type: 'SET_SUBMITTED' }, { submitted: true }],
  [{ type: 'REVEAL_BEST' }, { bestRevealed: true }],
  [{ type: 'SET_LOADING', loading: true }, { loading: true }],
  [{ type: 'SET_FEEDBACK', feedbackType: 'correct' }, { feedbackType: 'correct' }],
  [{ type: 'SET_ORIENTATION', orientation: 'black' }, { orientation: 'black' }],
  [{ type: 'SET_FEN', fen: FEN }, { fen: FEN }],
  [{ type: 'SET_ANIMATING', animating: true }, { animating: true }],
  [{ type: 'SET_EMPTY_STATE', emptyState: 'analyzing' }, { emptyState: 'analyzing' }],
  [{ type: 'SET_ERROR', error: 'failed' }, { error: 'failed' }],
  [{ type: 'SET_BOARD_FLIPPED', flipped: true }, { boardFlipped: true }],
  [{ type: 'SET_STARRED', starred: true }, { currentStarred: true }],
];

describe('trainerReducer', () => {
  it.each(SETTERS)('%o changes only its own field', (action, change) => {
    expect(trainerReducer(initialState, action)).toEqual({ ...initialState, ...change });
  });

  it('sets puzzle data and clears what the last puzzle left', () => {
    const state = trainerReducer(DIRTY, { type: 'SET_PUZZLE', puzzle: PUZZLE, animatePreMove: true });
    expect(state).toEqual({ ...DIRTY, ...CLEARED, puzzle: PUZZLE, loading: false });
  });

  it('locks only the board from the first render while a pre-move will animate', () => {
    const state = trainerReducer(initialState, { type: 'SET_PUZZLE', puzzle: WITH_PRE_MOVE, animatePreMove: true });
    expect(state.preMoveAnimating).toBe(true);
    expect(state.animating).toBe(false);
    expect(trainerReducer(state, { type: 'PRE_MOVE_DONE' }).preMoveAnimating).toBe(false);
  });

  it('does not lock when pre-move animation is disabled', () => {
    const state = trainerReducer(initialState, { type: 'SET_PUZZLE', puzzle: WITH_PRE_MOVE, animatePreMove: false });
    expect(state.preMoveAnimating).toBe(false);
  });

  it('pushes move to history', () => {
    const s1 = trainerReducer(initialState, { type: 'PUSH_MOVE', san: 'e4' });
    expect(s1.moveHistory).toEqual(['e4']);
    const s2 = trainerReducer(s1, { type: 'PUSH_MOVE', san: 'Nf3' });
    expect(s2.moveHistory).toEqual(['e4', 'Nf3']);
  });

  it('pops move from history', () => {
    const s1 = trainerReducer(
      { ...initialState, moveHistory: ['e4', 'Nf3'] },
      { type: 'POP_MOVE' },
    );
    expect(s1.moveHistory).toEqual(['e4']);
  });

  it('resets for new puzzle', () => {
    expect(trainerReducer(DIRTY, { type: 'RESET_FOR_NEW_PUZZLE' })).toEqual({ ...DIRTY, ...CLEARED, puzzle: null });
  });

  it('toggles result visibility', () => {
    const s1 = trainerReducer(initialState, { type: 'SET_RESULT_VISIBLE', visible: true });
    expect(s1.resultVisible).toBe(true);
    const s2 = trainerReducer(s1, { type: 'SET_RESULT_VISIBLE', visible: false });
    expect(s2.resultVisible).toBe(false);
  });

  it('manages line positions', () => {
    const pos = { fen: 'some-fen', moveHistory: ['e4'] };
    const s1 = trainerReducer(initialState, { type: 'PUSH_LINE_POSITION', position: pos });
    expect(s1.linePositions).toEqual([pos]);
    const s2 = trainerReducer(s1, { type: 'SET_LINE_VIEW_INDEX', index: 0 });
    expect(s2.lineViewIndex).toBe(0);
    const s3 = trainerReducer(s2, { type: 'CLEAR_LINE_NAVIGATION' });
    expect(s3.linePositions).toEqual([]);
    expect(s3.lineViewIndex).toBe(-1);
  });

  it('toggles shortcuts visibility', () => {
    const s1 = trainerReducer(initialState, { type: 'TOGGLE_SHORTCUTS' });
    expect(s1.shortcutsVisible).toBe(true);
    const s2 = trainerReducer(s1, { type: 'TOGGLE_SHORTCUTS' });
    expect(s2.shortcutsVisible).toBe(false);
  });
});
