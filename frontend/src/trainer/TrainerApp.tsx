import { useReducer, useContext, useState, useCallback, useEffect, useRef, useMemo } from 'preact/hooks';
import { TrainerContext, trainerReducer, initialState } from './context';
import { useFeature } from '../hooks/useFeature';
import { useFilters, type FiltersAPI } from './hooks/useFilters';
import { usePuzzle } from './hooks/usePuzzle';
import { useReviewQueue } from './hooks/useReviewQueue';
import { useBoardState } from './hooks/useBoardState';
import { useBoardSettings } from './hooks/useBoardSettings';
import { useLinePlayer } from './hooks/useLinePlayer';
import { useKeyboard } from './hooks/useKeyboard';
import { EvalBar } from './components/EvalBar';
import { Board } from './components/Board';
import { VimInput } from './components/VimInput';
import { ContextTags } from './components/ContextTags';
import { BoardPrompt } from './components/BoardPrompt';
import { ResultCard, type UserAttempt } from './components/ResultCard';
import { FiltersPanel, FilterSummary } from './components/FiltersPanel';
import { Modal } from '../components/feedback/Modal';
import { Button } from '../components/primitives/Button';
import { TACTICAL_PATTERNS } from '../shared/constants';
import { MoveActions } from './components/MoveActions';
import { PuzzleTools } from './components/PuzzleTools';
import { ShortcutsOverlay } from './components/ShortcutsOverlay';
import { ReviewBanner } from './components/ReviewBanner';
import { InboxZeroCard } from './components/InboxZeroCard';

export function TrainerApp(): preact.JSX.Element {
  const [state, dispatch] = useReducer(trainerReducer, initialState);
  const contextValue = useMemo(() => ({ state, dispatch }), [state, dispatch]);

  return (
    <TrainerContext.Provider value={contextValue}>
      <TrainerCore />
    </TrainerContext.Provider>
  );
}

function TrainerCore(): preact.JSX.Element {
  const { state, dispatch } = useContext(TrainerContext);
  const [submitting, setSubmitting] = useState(false);
  const [vimInputVisible, setVimInputVisible] = useState(false);
  const [userAttempt, setUserAttempt] = useState<UserAttempt | null>(null);
  const [feedbackTitle, setFeedbackTitle] = useState('');
  const [feedbackDetail, setFeedbackDetail] = useState('');
  const gameRef = useRef<ChessInstance | null>(null);
  const retryTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastPuzzleIdRef = useRef<string | null>(null);
  const submissionPendingRef = useRef(false);

  const hasPreMoveFeature = useFeature('trainer.pre_move');
  const srsEnabled = useFeature('trainer.srs');
  const hasTacticalFilter = useFeature('trainer.filter.tactical');
  const reviewQueue = useReviewQueue(srsEnabled);
  const inReview = reviewQueue.session !== null;
  const [showInboxZero, setShowInboxZero] = useState(false);
  const [srsSuspended, setSrsSuspended] = useState(false);
  const countedReviewRef = useRef<string | null>(null);

  // Sync game from puzzle — synchronous, not in effect
  if (state.puzzle && state.puzzle.game_id !== lastPuzzleIdRef.current) {
    lastPuzzleIdRef.current = state.puzzle.game_id;
    gameRef.current = new Chess(state.puzzle.fen);
  } else if (!state.puzzle && lastPuzzleIdRef.current) {
    lastPuzzleIdRef.current = null;
    gameRef.current = null;
  }

  const puzzleApi = usePuzzle();
  useBoardSettings();

  // Filters — a change loads a new puzzle after the next render, so the request sees the new filters.
  // While the drawer is open the load waits until it closes.
  const filtersRef = useRef<FiltersAPI | null>(null);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const filtersOpenRef = useRef(false);
  filtersOpenRef.current = filtersOpen;
  const filtersReloadPendingRef = useRef(false);
  const [filterLoadRequest, setFilterLoadRequest] = useState(0);
  const filtersApi = useFilters(useCallback(() => {
    if (filtersOpenRef.current) {
      filtersReloadPendingRef.current = true;
      return;
    }
    setFilterLoadRequest(n => n + 1);
  }, []));
  filtersRef.current = filtersApi;
  const closeFilters = useCallback(() => {
    setFiltersOpen(false);
    if (filtersReloadPendingRef.current) {
      filtersReloadPendingRef.current = false;
      setFilterLoadRequest(n => n + 1);
    }
  }, []);
  useEffect(() => {
    if (filterLoadRequest === 0) return;
    setUserAttempt(null);
    void puzzleApi.loadPuzzle(filtersRef.current?.getFilterParams(), { force: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- runs once per request; puzzleApi changes identity every render
  }, [filterLoadRequest]);

  // Line player
  const { playBestMove, playRefutation, navigateLine } = useLinePlayer(gameRef);

  // Board state (highlights + arrows)
  const { highlights, arrows } = useBoardState(
    gameRef.current,
    filtersApi.state.showArrows,
    filtersApi.state.showThreats,
    filtersApi.state.showTactics,
    // A repeated game blunder keeps its red error highlight instead of the user-move one.
    state.feedbackType === 'blunder' ? null : userAttempt?.uci ?? null,
  );

  // Pre-move animation config
  const animateFrom = useMemo(() => {
    const puzzle = state.puzzle;
    if (!puzzle || !hasPreMoveFeature || !puzzle.pre_move_uci || !puzzle.pre_move_fen) return null;
    return {
      fen: puzzle.pre_move_fen,
      from: puzzle.pre_move_uci.slice(0, 2),
      to: puzzle.pre_move_uci.slice(2, 4),
      onComplete: () => { dispatch({ type: 'PRE_MOVE_DONE' }); },
    };
  }, [state.puzzle, hasPreMoveFeature, dispatch]);

  // Submit move
  const handleSubmit = useCallback(async () => {
    if (submissionPendingRef.current) return;
    const game = gameRef.current;
    if (!game) return;
    const history = game.history({ verbose: true });
    const lastMove = history[history.length - 1];
    if (!lastMove) return;

    submissionPendingRef.current = true;
    const uci = lastMove.from + lastMove.to + (lastMove.promotion || '');
    setSubmitting(true);
    const data = await puzzleApi.submitMove(uci);
    submissionPendingRef.current = false;
    setSubmitting(false);

    if (!data) {
      setFeedbackTitle(t('trainer.feedback.error'));
      setFeedbackDetail(t('trainer.feedback.submit_failed'));
      dispatch({ type: 'SET_RESULT_VISIBLE', visible: true });
      return;
    }

    setSrsSuspended(Boolean(data.srs_suspended));
    if (inReview && state.puzzle) {
      const reviewKey = `${state.puzzle.game_id}:${String(state.puzzle.ply)}`;
      if (countedReviewRef.current !== reviewKey) {
        countedReviewRef.current = reviewKey;
        reviewQueue.recordResult();
      }
    }

    if (!data.is_best) {
      setUserAttempt({ san: data.user_san, uci: data.user_uci, evalDisplay: data.user_eval_display });
    }
    if (data.is_best) {
      setFeedbackTitle(t('trainer.feedback.excellent'));
      setFeedbackDetail(t('trainer.feedback.found_best'));
      dispatch({ type: 'SET_FEEDBACK', feedbackType: 'correct' });
    } else if (data.is_blunder) {
      setFeedbackTitle(t('trainer.feedback.same_blunder'));
      setFeedbackDetail(t('trainer.feedback.same_blunder_detail', { userMove: data.user_san }));
      dispatch({ type: 'SET_FEEDBACK', feedbackType: 'blunder' });
    } else {
      const evalDiff = Math.abs(data.user_eval - (state.puzzle?.eval_before ?? 0));
      if (evalDiff < 50) {
        setFeedbackTitle(t('trainer.feedback.good_move'));
        setFeedbackDetail(t('trainer.feedback.good_move_detail', { userMove: data.user_san }));
        dispatch({ type: 'SET_FEEDBACK', feedbackType: 'good' });
      } else {
        setFeedbackTitle(t('trainer.feedback.not_quite'));
        setFeedbackDetail(t('trainer.feedback.not_quite_detail', { userMove: data.user_san, userEval: data.user_eval_display }));
        dispatch({ type: 'SET_FEEDBACK', feedbackType: 'not-quite' });
      }
    }

    dispatch({ type: 'REVEAL_BEST' });
    dispatch({ type: 'SET_RESULT_VISIBLE', visible: true });
  }, [puzzleApi, state.puzzle, dispatch, inReview, reviewQueue]);

  // Board move handler
  const handleSubmitRef = useRef(handleSubmit);
  handleSubmitRef.current = handleSubmit;

  const onBoardMove = useCallback((orig: string, dest: string, move: { san: string; from: string; to: string; promotion?: string }) => {
    if (state.animating) return;
    const game = gameRef.current;
    if (!game) return;

    dispatch({ type: 'SET_FEN', fen: game.fen() });

    if (state.bestRevealed) {
      dispatch({ type: 'PUSH_MOVE', san: move.san });
    } else if (!state.submitted) {
      void handleSubmitRef.current();
    }
  }, [state.animating, state.bestRevealed, state.submitted, dispatch]);

  // Reveal best move
  const handleReveal = useCallback(() => {
    if (state.bestRevealed) {
      dispatch({ type: 'SET_RESULT_VISIBLE', visible: !state.resultVisible });
    } else {
      setFeedbackTitle(t('trainer.feedback.best_revealed'));
      setFeedbackDetail(t('trainer.feedback.best_revealed_detail'));
      dispatch({ type: 'REVEAL_BEST' });
      dispatch({ type: 'SET_RESULT_VISIBLE', visible: true });
    }
  }, [state.bestRevealed, state.resultVisible, dispatch]);

  // Reset position
  const handleReset = useCallback(() => {
    if (state.animating) return;
    const puzzle = state.puzzle;
    if (!puzzle) return;
    gameRef.current = new Chess(puzzle.fen);
    dispatch({ type: 'SET_FEN', fen: puzzle.fen });
    dispatch({ type: 'CLEAR_LINE_NAVIGATION' });
    if (!state.bestRevealed) {
      dispatch({ type: 'SET_RESULT_VISIBLE', visible: false });
    }
  }, [state.animating, state.puzzle, state.bestRevealed, dispatch]);

  // Undo
  const handleUndo = useCallback(() => {
    if (state.animating) return;
    const game = gameRef.current;
    if (!game || game.history().length === 0) return;
    game.undo();
    dispatch({ type: 'SET_FEN', fen: game.fen() });
    dispatch({ type: 'POP_MOVE' });
  }, [state.animating, dispatch]);

  // Flip board
  const handleFlip = useCallback(() => {
    const puzzle = state.puzzle;
    if (!puzzle) return;
    const flipped = !state.boardFlipped;
    dispatch({ type: 'SET_BOARD_FLIPPED', flipped });
    const base = puzzle.player_color === 'black' ? 'black' : 'white';
    dispatch({ type: 'SET_ORIENTATION', orientation: flipped ? (base === 'white' ? 'black' : 'white') : base });
  }, [state.puzzle, state.boardFlipped, dispatch]);

  // Lichess analysis
  const openLichess = useCallback(() => {
    const puzzle = state.puzzle;
    const game = gameRef.current;
    if (!puzzle || !game) return;
    const fen = game.fen().replace(/ /g, '_');
    const lichessArrows: string[] = [];
    if (game.fen() === puzzle.fen) {
      if (puzzle.blunder_uci && puzzle.blunder_uci.length >= 4) lichessArrows.push(`R${puzzle.blunder_uci.slice(0, 2)}${puzzle.blunder_uci.slice(2, 4)}`);
      if (puzzle.best_move_uci && puzzle.best_move_uci.length >= 4) lichessArrows.push(`G${puzzle.best_move_uci.slice(0, 2)}${puzzle.best_move_uci.slice(2, 4)}`);
    }
    const hash = lichessArrows.length > 0 ? '#' + lichessArrows.join(',') : '';
    window.open(`https://lichess.org/analysis/${fen}?color=${puzzle.player_color}${hash}`, '_blank');
  }, [state.puzzle]);

  // Review session
  const loadNextReview = useCallback(async () => {
    setUserAttempt(null);
    setSrsSuspended(false);
    const loaded = await puzzleApi.loadReviewPuzzle();
    if (!loaded) setShowInboxZero(true);
  }, [puzzleApi]);

  const handleStartReview = useCallback(() => {
    reviewQueue.startSession();
    void loadNextReview();
  }, [reviewQueue, loadNextReview]);

  const handleInboxZeroContinue = useCallback(() => {
    setShowInboxZero(false);
    reviewQueue.endSession();
    void puzzleApi.loadPuzzle(filtersApi.getFilterParams());
  }, [reviewQueue, puzzleApi, filtersApi]);

  // Next puzzle
  const handleNext = useCallback(() => {
    trackEvent('Puzzle Next');
    setUserAttempt(null);
    setSrsSuspended(false);
    if (inReview) {
      const session = reviewQueue.session;
      if (session && session.done >= session.total) {
        setShowInboxZero(true);
      } else {
        void loadNextReview();
      }
      return;
    }
    void puzzleApi.loadPuzzle(filtersApi.getFilterParams());
  }, [puzzleApi, filtersApi, inReview, reviewQueue.session, loadNextReview]);

  // Keyboard shortcuts
  useKeyboard({
    next: handleNext,
    reset: handleReset,
    undo: handleUndo,
    flip: handleFlip,
    reveal: handleReveal,
    playBest: playBestMove,
    lichess: openLichess,
    vimInput: () => {
      if (!state.animating && !state.submitted && state.puzzle) {
        setVimInputVisible(true);
      }
    },
    toggleShortcuts: () => { dispatch({ type: 'TOGGLE_SHORTCUTS' }); },
    navigateLine,
    toggleArrows: () => { filtersApi.setShowArrows(!filtersApi.state.showArrows); },
    toggleThreats: () => { filtersApi.setShowThreats(!filtersApi.state.showThreats); },
    isAnimating: state.animating,
    isVimInputActive: vimInputVisible,
    isShortcutsVisible: state.shortcutsVisible,
    isFiltersOpen: filtersOpen,
    isResultVisible: state.resultVisible,
    hideResult: () => { dispatch({ type: 'SET_RESULT_VISIBLE', visible: false }); },
  });

  // Initial load
  useEffect(() => {
    const urlParams = new URLSearchParams(window.location.search);
    const deepGameId = urlParams.get('game_id');
    const deepPly = urlParams.get('ply');
    const deepPattern = TACTICAL_PATTERNS.find(p => p.value === urlParams.get('pattern'))?.value;
    if (deepGameId && deepPly) {
      void puzzleApi.loadSpecificPuzzle(deepGameId, deepPly);
    } else if (deepPattern && hasTacticalFilter) {
      // The filter change schedules the first load, so the request already carries the pattern.
      filtersApi.focusTacticalPattern(deepPattern);
      urlParams.delete('pattern');
      const query = urlParams.toString();
      window.history.replaceState(null, '', `${window.location.pathname}${query ? `?${query}` : ''}`);
    } else {
      void puzzleApi.loadPuzzle(filtersApi.getFilterParams());
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- mount-only: deep-link check runs once; puzzleApi/filtersApi change identity every render and would re-trigger loads
  }, []);

  // Retry for analyzing state
  useEffect(() => {
    if (state.emptyState === 'analyzing') {
      retryTimerRef.current = setTimeout(() => {
        void puzzleApi.loadPuzzle(filtersApi.getFilterParams());
      }, 5000);
      return () => {
        if (retryTimerRef.current) clearTimeout(retryTimerRef.current);
      };
    }
  }, [state.emptyState, puzzleApi, filtersApi]);

  // Review session cleared — inbox zero
  if (showInboxZero) {
    return (
      <div class="trainer-page">
        <InboxZeroCard onContinue={handleInboxZeroContinue} />
      </div>
    );
  }

  // Empty state / error
  if (state.emptyState || state.error) {
    const srsQueueStatus = reviewQueue.status;
    return (
      <div class="trainer-page">
        <div class="empty-state" id="emptyState">
          <h2>{state.error || t(`trainer.empty.${state.emptyState ?? 'default'}_title`)}</h2>
          <p>{t(`trainer.empty.${state.emptyState ?? 'default'}_message`)}</p>
          {srsEnabled && (state.emptyState === 'no_blunders' || state.emptyState === 'no_matching')
            && srsQueueStatus && srsQueueStatus.active > 0 && srsQueueStatus.next_due_at && (
            <p class="empty-state-srs-hint">
              {t('trainer.srs.empty_hint', {
                count: srsQueueStatus.active,
                date: new Date(srsQueueStatus.next_due_at).toLocaleDateString(),
              })}
            </p>
          )}
          {state.emptyState === 'no_matching' ? (
            <button onClick={filtersApi.clearAllFilters}>
              {t('trainer.empty.no_matching_action')}
            </button>
          ) : (
            <a href="/management">{t(`trainer.empty.${state.emptyState ?? 'default'}_action`)}</a>
          )}
        </div>
      </div>
    );
  }

  // Initial load — hide layout until first puzzle arrives to prevent layout shift
  if (!state.puzzle) {
    return <div class="trainer-page" />;
  }

  const interactive = !state.animating && !state.preMoveAnimating && !state.submitted
    && !submitting && !!state.puzzle;

  return (
    <div class="trainer-page">
      <div class="trainer-main" id="trainerLayout">
        <div class="trainer-board-area">
          {reviewQueue.session && (
            <span class="srs-session-progress" data-testid="srs-session-progress">
              {reviewQueue.session.done} / {reviewQueue.session.total}
            </span>
          )}
          <ContextTags puzzle={state.puzzle} />
          <div class="board-eval-wrapper">
            <EvalBar cp={state.puzzle.eval_before} />
            <div id="boardWrapper">
              <Board
                fen={state.fen}
                orientation={state.orientation}
                interactive={interactive}
                coordinates={filtersApi.state.showCoordinates}
                highlights={highlights}
                arrows={arrows}
                gameRef={gameRef}
                onMove={onBoardMove}
                animateFrom={animateFrom}
              />
              <VimInput
            visible={vimInputVisible}
            game={gameRef.current}
            interactive={interactive}
            onMove={(move) => {
              onBoardMove(move.from, move.to, move);
              setVimInputVisible(false);
            }}
            onClose={() => { setVimInputVisible(false); }}
          />
            </div>
          </div>
          <BoardPrompt
            submitted={state.submitted}
            bestRevealed={state.bestRevealed}
            submitting={submitting}
            hasPuzzle={!!state.puzzle}
          />
          <MoveActions
            hasPuzzle={!!state.puzzle}
            bestRevealed={state.bestRevealed}
            onReset={handleReset}
            onReveal={handleReveal}
            onNext={handleNext}
          />
        </div>

        <div class="trainer-panel">
          {srsEnabled && !inReview && (
            <ReviewBanner dueCount={reviewQueue.dueCount} onStart={handleStartReview} />
          )}
          <div class="panel-section panel-actions">
            <PuzzleTools
              puzzle={state.puzzle}
              starred={state.currentStarred}
              onStarredChange={(starred: boolean) => { dispatch({ type: 'SET_STARRED', starred }); }}
              onShowShortcuts={() => { dispatch({ type: 'TOGGLE_SHORTCUTS' }); }}
            />
          </div>
          {!inReview && <FilterSummary filters={filtersApi} onChange={() => { setFiltersOpen(true); }} />}
          <ResultCard
            visible={state.resultVisible}
            feedbackType={state.feedbackType}
            feedbackTitle={feedbackTitle}
            feedbackDetail={feedbackDetail}
            puzzle={state.puzzle}
            bestRevealed={state.bestRevealed}
            userAttempt={userAttempt}
            moveHistory={state.moveHistory}
            srsSuspended={srsSuspended}
            onPlayBest={playBestMove}
            onPlayRefutation={playRefutation}
            onNext={handleNext}
          />
        </div>
      </div>

      <div class="sr-only" role="status" aria-live="polite" id="resultAnnouncement">
        {state.resultVisible ? `${feedbackTitle} ${feedbackDetail}`.trim() : ''}
      </div>

      <Modal open={filtersOpen} onClose={closeFilters} title={t('trainer.filters.title')} placement="side">
        <FiltersPanel filters={filtersApi} />
        <div class="filters-drawer-footer">
          <Button testId="apply-filters" onClick={closeFilters}>{t('trainer.filters.apply')}</Button>
        </div>
      </Modal>

      <ShortcutsOverlay
        visible={state.shortcutsVisible}
        onClose={() => { dispatch({ type: 'TOGGLE_SHORTCUTS' }); }}
      />
    </div>
  );
}
