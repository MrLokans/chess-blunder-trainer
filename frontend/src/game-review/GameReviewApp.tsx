import { useState, useEffect, useRef, useCallback, useMemo } from 'preact/hooks';
import { client, ApiError } from '../shared/api';
import { MoveSequence, ReadOnlyBoard, PlaybackController } from '../shared/sequence-player';
import { AnalysisBoard } from '../shared/analysis-board';
import { applyBoardTheme, applyPieceSet } from '../shared/board-theme';
import { Button } from '../components/primitives/Button';
import { Alert } from '../components/feedback/Alert';
import { updateEvalBar } from '../shared/eval-bar';
import { useAsyncData } from '../hooks/useAsyncData';
import { AsyncBoundary } from '../components/feedback/AsyncBoundary';
import { EvalChart, evalFromWhite } from './eval-chart';
import { EngineControls } from './EngineControls';
import { EngineLinesPanel } from './EngineLinesPanel';
import { useAnalysisMode } from './useAnalysisMode';
import type { ReviewMove, ReviewData } from '../types/api';
import { scrollBehavior } from '../shared/motion';

const TRANSPORT_ICONS = {
  first: <><polygon points="19 20 9 12 19 4 19 20" /><line x1="5" y1="19" x2="5" y2="5" /></>,
  prev: <polyline points="15 18 9 12 15 6" />,
  play: <polygon points="6 4 20 12 6 20 6 4" />,
  pause: <><rect x="6" y="4" width="4" height="16" /><rect x="14" y="4" width="4" height="16" /></>,
  next: <polyline points="9 18 15 12 9 6" />,
  last: <><polygon points="5 4 15 12 5 20 5 4" /><line x1="19" y1="5" x2="19" y2="19" /></>,
  flip: <path d="M7 20V4M3 8l4-4 4 4M17 4v16M13 16l4 4 4-4" />,
};

function TransportIcon({ name }: { name: keyof typeof TRANSPORT_ICONS }) {
  return (
    <svg class="review-nav-icon" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square">
      {TRANSPORT_ICONS[name]}
    </svg>
  );
}

interface MovePair {
  white: (ReviewMove & { index: number }) | null;
  black: (ReviewMove & { index: number }) | null;
}

function deriveOutcome(result: string, playerColor: string): string {
  if (result === '1/2-1/2') return t('game_review.result.draw');
  const whiteWon = result === '1-0';
  const playerWon = (playerColor === 'white') === whiteWon;
  return playerWon ? t('game_review.result.win') : t('game_review.result.loss');
}

function buildMovePairs(moves: ReviewMove[]): Map<number, MovePair> {
  const pairs = new Map<number, MovePair>();
  for (let i = 0; i < moves.length; i++) {
    const m = moves[i];
    if (!m) continue;
    const num = m.move_number;
    if (!pairs.has(num)) {
      pairs.set(num, { white: null, black: null });
    }
    const entry = pairs.get(num);
    if (!entry) continue;
    if (m.player === 'white') {
      entry.white = { ...m, index: i };
    } else {
      entry.black = { ...m, index: i };
    }
  }
  return pairs;
}

interface MoveCellProps {
  moveInfo: (ReviewMove & { index: number }) | null;
  activeIndex: number;
  onSelect: (index: number) => void;
}

function MoveCell({ moveInfo, activeIndex, onSelect }: MoveCellProps) {
  if (!moveInfo) return <span class="review-move-cell" />;

  const isActive = moveInfo.index === activeIndex;
  const cls = 'review-move-cell' + (isActive ? ' active' : '');

  return (
    <span
      class={cls}
      data-index={moveInfo.index}
      onClick={() => { onSelect(moveInfo.index); }}
    >
      {moveInfo.classification && moveInfo.classification !== 'normal' && (
        <span class={`review-move-dot ${moveInfo.classification}`} />
      )}
      {moveInfo.san}
    </span>
  );
}

interface MoveListProps {
  moves: ReviewMove[];
  activeIndex: number;
  onSelect: (index: number) => void;
}

function MoveList({ moves, activeIndex, onSelect }: MoveListProps) {
  const listRef = useRef<HTMLDivElement>(null);
  // `moves` is stable for the game's lifetime, but the parent re-renders on every
  // engine tick — memoize so the pairs aren't rebuilt over all moves each time.
  const pairs = useMemo(() => buildMovePairs(moves), [moves]);

  useEffect(() => {
    const list = listRef.current;
    if (!list) return;
    // Not scrollIntoView: it would also scroll the page on narrow screens.
    const listBox = list.getBoundingClientRect();
    const cellBox = list.querySelector(`[data-index="${String(activeIndex)}"]`)?.getBoundingClientRect();
    const delta = cellBox
      ? Math.min(0, cellBox.top - listBox.top) + Math.max(0, cellBox.bottom - listBox.bottom)
      : -list.scrollTop;
    if (delta) list.scrollBy({ top: delta, behavior: scrollBehavior() });
  }, [activeIndex]);

  return (
    <div class="review-move-list" id="reviewMoveList" ref={listRef}>
      {Array.from(pairs.entries()).map(([num, pair]) => (
        <div key={num} class="review-move-row">
          <span class="review-move-num">{num}.</span>
          <MoveCell moveInfo={pair.white} activeIndex={activeIndex} onSelect={onSelect} />
          <MoveCell moveInfo={pair.black} activeIndex={activeIndex} onSelect={onSelect} />
        </div>
      ))}
    </div>
  );
}

interface EvalChartProps {
  moves: ReviewMove[];
  activeIndex: number;
  onSelect: (index: number) => void;
}

function EvalChartCanvas({ moves, activeIndex, onSelect }: EvalChartProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const chartRef = useRef<EvalChart | null>(null);

  useEffect(() => {
    if (!canvasRef.current) return;
    chartRef.current = new EvalChart(canvasRef.current);
    chartRef.current.render(moves);
    chartRef.current.onClick(onSelect);
    return () => {
      chartRef.current?.destroy();
      chartRef.current = null;
    };
  }, [moves, onSelect]);

  useEffect(() => {
    chartRef.current?.setActivePly(activeIndex);
  }, [activeIndex]);

  useEffect(() => {
    const onThemeChange = (): void => { chartRef.current?.render(moves); };
    window.addEventListener('themechange', onThemeChange);
    return () => { window.removeEventListener('themechange', onThemeChange); };
  }, [moves]);

  return <canvas ref={canvasRef} id="reviewEvalChart" />;
}

interface EvalBarProps {
  moves: ReviewMove[];
  activeIndex: number;
  liveCp?: number | null;
}

function EvalBar({ moves, activeIndex, liveCp }: EvalBarProps) {
  const fillRef = useRef<HTMLDivElement>(null);
  const valueRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!fillRef.current || !valueRef.current) return;
    if (liveCp != null) {
      updateEvalBar(liveCp, 'white', fillRef.current, valueRef.current);
      return;
    }
    if (moves.length > 0 && activeIndex >= 0 && activeIndex < moves.length) {
      const move = moves[activeIndex];
      if (!move) return;
      updateEvalBar(evalFromWhite(move), 'white', fillRef.current, valueRef.current);
    } else {
      updateEvalBar(0, 'white', fillRef.current, valueRef.current);
    }
  }, [moves, activeIndex, liveCp]);

  return (
    <div class="eval-bar-container" id="reviewEvalBarContainer">
      <div class="eval-value" ref={valueRef} id="reviewEvalValue">0.0</div>
      <div class="eval-bar" id="reviewEvalBar">
        <div class="eval-bar-fill" ref={fillRef} id="reviewEvalBarFill" style="height: 50%" />
      </div>
    </div>
  );
}

function deriveOrientation(game: ReviewData['game']): 'white' | 'black' {
  if (game.username && game.black.toLowerCase() === game.username.toLowerCase()) {
    return 'black';
  }
  return 'white';
}

// useAsyncData normalizes any thrown error to its `.message`; rethrowing a
// translated Error keeps the App's "not found vs generic" distinction without
// leaking the raw API message into the UI.
async function fetchReview(gameId: string, signal: AbortSignal): Promise<ReviewData> {
  let review: ReviewData;
  try {
    review = await client.gameReview.getReview(gameId);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) {
      throw new Error(t('game_review.not_found'));
    }
    if (signal.aborted || (err instanceof DOMException && err.name === 'AbortError')) throw err;
    console.error('Failed to load game review:', err);
    throw new Error(t('common.error'));
  }

  const boardSettings = await client.settings.getBoard().catch(() => null);
  if (boardSettings) {
    applyBoardTheme(boardSettings.board_light, boardSettings.board_dark);
    applyPieceSet(boardSettings.piece_set || 'gioco');
  }

  return review;
}

interface GameReviewAppProps {
  gameId: string | null;
  startPly?: number | null;
}

export function GameReviewApp({ gameId, startPly }: GameReviewAppProps) {
  const state = useAsyncData<ReviewData>(
    (signal) => {
      if (!gameId) return Promise.reject(new Error(t('game_review.not_found')));
      return fetchReview(gameId, signal);
    },
    [gameId],
  );

  if (state.error !== null) {
    return (
      <div class="review-page" id="reviewPage">
        <div class="review-error" id="reviewError">
          <Alert type="error" message={state.error} />
          {/* eslint-disable-next-line no-restricted-syntax -- navigational anchor, not a <button>; <Button> renders only <button> */}
          <a href="/" class="btn btn-primary">{t('common.back_to_trainer')}</a>
        </div>
      </div>
    );
  }

  return (
    <AsyncBoundary state={state} isEmpty={() => false}>
      {(data) => <ReviewView data={data} startPly={startPly} />}
    </AsyncBoundary>
  );
}

interface ReviewViewProps {
  data: ReviewData;
  startPly?: number | null;
}

function ReviewView({ data, startPly }: ReviewViewProps) {
  const [orientation, setOrientation] = useState<'white' | 'black'>(() => deriveOrientation(data.game));
  const [activeIndex, setActiveIndex] = useState(-1);
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentFen, setCurrentFen] = useState('');

  const sequenceRef = useRef<MoveSequence | null>(null);
  const boardRef = useRef<ReadOnlyBoard | null>(null);
  const analysisBoardRef = useRef<AnalysisBoard | null>(null);
  const exploreGameRef = useRef<ChessInstance | null>(null);
  const playbackRef = useRef<PlaybackController | null>(null);
  const initializedRef = useRef(false);
  const orientationRef = useRef(orientation);
  orientationRef.current = orientation;

  const analysis = useAnalysisMode({
    currentFen,
    boardRef: analysisBoardRef,
    exploreGameRef,
  });
  const { analysisMode, resetExploration } = analysis;

  const handleExploreMoveRef = useRef<() => void>(() => {});
  handleExploreMoveRef.current = analysis.handleExploreMove;

  const positionBoard = useCallback((fen: string, lastMove: { from: string; to: string } | null) => {
    boardRef.current?.setPosition(fen, lastMove);
    const ab = analysisBoardRef.current;
    if (ab) {
      const game = exploreGameRef.current;
      if (game) game.load(fen);
      ab.setPosition(game ?? new Chess(fen), lastMove ? [lastMove.from, lastMove.to] : null);
    }
    setCurrentFen(fen);
    resetExploration(fen);
  }, [resetExploration]);

  const goToIndex = useCallback((index: number) => {
    const seq = sequenceRef.current;
    const pb = playbackRef.current;
    if (!seq || !pb) return;
    pb.pause();
    setIsPlaying(false);
    seq.goTo(index);
    positionBoard(seq.fen, seq.lastMove);
    setActiveIndex(seq.currentIndex);
  }, [positionBoard]);

  const goFirst = useCallback(() => {
    const seq = sequenceRef.current;
    const pb = playbackRef.current;
    if (!seq || !pb) return;
    pb.pause();
    setIsPlaying(false);
    seq.goToStart();
    positionBoard(seq.fen, null);
    setActiveIndex(seq.currentIndex);
  }, [positionBoard]);

  const goPrev = useCallback(() => {
    const seq = sequenceRef.current;
    const pb = playbackRef.current;
    if (!seq || !pb) return;
    pb.pause();
    setIsPlaying(false);
    const result = seq.stepBack();
    if (result) positionBoard(seq.fen, result.lastMove);
    setActiveIndex(seq.currentIndex);
  }, [positionBoard]);

  const goNext = useCallback(() => {
    const seq = sequenceRef.current;
    const pb = playbackRef.current;
    if (!seq || !pb) return;
    pb.pause();
    setIsPlaying(false);
    const result = seq.stepForward();
    if (result) positionBoard(result.fen, result.lastMove);
    setActiveIndex(seq.currentIndex);
  }, [positionBoard]);

  const goLast = useCallback(() => {
    const seq = sequenceRef.current;
    const pb = playbackRef.current;
    if (!seq || !pb) return;
    pb.pause();
    setIsPlaying(false);
    seq.goToEnd();
    positionBoard(seq.fen, seq.lastMove);
    setActiveIndex(seq.currentIndex);
  }, [positionBoard]);

  const togglePlayPause = useCallback(() => {
    const seq = sequenceRef.current;
    const pb = playbackRef.current;
    if (!seq || !pb) return;
    if (seq.isAtEnd) {
      seq.goToStart();
      positionBoard(seq.fen, null);
      setActiveIndex(seq.currentIndex);
    }
    pb.toggle();
    setIsPlaying(pb.isPlaying);
  }, [positionBoard]);

  const flipBoard = useCallback(() => {
    setOrientation(prev => {
      const next = prev === 'white' ? 'black' : 'white';
      boardRef.current?.setOrientation(next);
      analysisBoardRef.current?.setOrientation(next);
      return next;
    });
  }, []);

  const tickRef = useRef<() => void>(() => {});
  tickRef.current = () => {
    const seq = sequenceRef.current;
    const pb = playbackRef.current;
    if (!seq || !pb) return;
    if (seq.isAtEnd) {
      pb.pause();
      setIsPlaying(false);
      return;
    }
    const result = seq.stepForward();
    if (result) positionBoard(result.fen, result.lastMove);
    setActiveIndex(seq.currentIndex);
  };

  useEffect(() => {
    if (initializedRef.current) return;
    initializedRef.current = true;

    const sanMoves = data.moves.map(m => m.san);
    const seq = new MoveSequence(sanMoves);
    sequenceRef.current = seq;

    const pb = new PlaybackController({
      speed: 1000,
      onTick: () => { tickRef.current(); },
    });
    playbackRef.current = pb;

    if (startPly != null) {
      const moveIndex = data.moves.findIndex(m => m.ply === startPly);
      if (moveIndex >= 0) {
        seq.goTo(moveIndex);
      }
    }

    setActiveIndex(seq.currentIndex);
    setCurrentFen(seq.fen);

    return () => {
      pb.destroy();
      sequenceRef.current = null;
      playbackRef.current = null;
      initializedRef.current = false;
    };
  }, [data, startPly]);

  useEffect(() => {
    const seq = sequenceRef.current;
    if (!seq) return;
    const boardEl = document.getElementById('reviewBoard');
    if (!boardEl) return;

    let analysisBoard: AnalysisBoard | null = null;
    let readOnlyBoard: ReadOnlyBoard | null = null;

    if (analysisMode) {
      const game = new Chess(seq.fen);
      exploreGameRef.current = game;
      analysisBoard = new AnalysisBoard(boardEl, {
        orientation: orientationRef.current,
        gameRef: () => exploreGameRef.current ?? game,
        onMove: () => { handleExploreMoveRef.current(); },
      });
      const lm = seq.lastMove;
      analysisBoard.setPosition(game, lm ? [lm.from, lm.to] : null);
      analysisBoardRef.current = analysisBoard;
    } else {
      readOnlyBoard = new ReadOnlyBoard(boardEl, {
        orientation: orientationRef.current,
        fen: seq.fen,
      });
      readOnlyBoard.setPosition(seq.fen, seq.lastMove);
      boardRef.current = readOnlyBoard;
    }

    return () => {
      analysisBoard?.destroy();
      readOnlyBoard?.destroy();
      analysisBoardRef.current = null;
      boardRef.current = null;
      exploreGameRef.current = null;
    };
  }, [data, analysisMode]);

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA') return;
      switch (e.key) {
        case 'ArrowLeft':  e.preventDefault(); goPrev(); break;
        case 'ArrowRight': e.preventDefault(); goNext(); break;
        case 'Home':       e.preventDefault(); goFirst(); break;
        case 'End':        e.preventDefault(); goLast(); break;
        case 'f': case 'F': flipBoard(); break;
        case ' ':          e.preventDefault(); togglePlayPause(); break;
      }
    };
    document.addEventListener('keydown', handler);
    return () => { document.removeEventListener('keydown', handler); };
  }, [goPrev, goNext, goFirst, goLast, flipBoard, togglePlayPause]);

  const { game, moves, analyzed } = data;
  const playerColor = orientation;
  const atStart = activeIndex < 0;
  const atEnd = activeIndex >= moves.length - 1;

  return (
    <div class="review-page" id="reviewPage">
      <div class="review-content" id="reviewContent">
        <div class="review-main">
          <div class="review-board-area">
            <div class="context-tags">
              <span class="context-tag" id="reviewColorTag">
                <span class={`color-indicator ${playerColor}-piece`} id="reviewColorIndicator" />
                <span id="reviewColorText">
                  {playerColor === 'black' ? t('chess.color.black') : t('chess.color.white')}
                </span>
              </span>
              {game.result && (
                <>
                  <span class="context-tag-separator" id="reviewResultSep">·</span>
                  <span class="context-tag phase-highlight" id="reviewResultBadge">
                    {deriveOutcome(game.result, playerColor)}
                  </span>
                </>
              )}
              {game.game_url && (
                <>
                  <span class="context-tag-separator" id="reviewLinkSep">·</span>
                  <a
                    id="reviewSourceLink"
                    href={game.game_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    class="context-tag-link"
                  >
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                      <path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" />
                      <polyline points="15 3 21 3 21 9" />
                      <line x1="10" y1="14" x2="21" y2="3" />
                    </svg>
                    {t('trainer.link.original_game')}
                  </a>
                </>
              )}
            </div>

            <div class="board-eval-wrapper">
              {(analyzed || analysisMode) && (
                <EvalBar moves={moves} activeIndex={activeIndex} liveCp={analysis.evalCp} />
              )}
              <div class="review-board" id="reviewBoardWrapper">
                <div class="cg-wrap-board" id="reviewBoard" />
              </div>
            </div>

            {analyzed && (
              <div class="review-eval-chart" id="reviewEvalChartContainer">
                <EvalChartCanvas moves={moves} activeIndex={activeIndex} onSelect={goToIndex} />
              </div>
            )}
          </div>

          <div class="review-panel">
            {!analyzed && (
              <div class="review-not-analyzed" id="reviewNotAnalyzed">
                {t('game_review.no_analysis')}
              </div>
            )}

            {analysis.enabled && (
              <EngineControls
                analysisMode={analysis.analysisMode}
                multipv={analysis.multipv}
                maxDepth={analysis.maxDepth}
                depth={analysis.depth}
                showArrows={analysis.showArrows}
                showThreats={analysis.showThreats}
                exploring={analysis.exploring}
                onToggleAnalysis={analysis.onToggleAnalysis}
                onMultiPv={analysis.setMultiPv}
                onMaxDepth={analysis.setMaxDepth}
                onToggleArrows={analysis.onToggleArrows}
                onToggleThreats={analysis.onToggleThreats}
                onBackToGame={analysis.backToGame}
              />
            )}

            {analysisMode && (
              <div class="review-engine" id="reviewEngine">
                {analysis.status === 'loading' && (
                  <div class="engine-status" id="engineStatusLoading">{t('game_review.engine.loading')}</div>
                )}
                {analysis.status === 'error' && (
                  <div class="engine-status engine-status-error" id="engineStatusError">{t('game_review.engine.error')}</div>
                )}
                {analysis.status === 'ready' && (
                  <EngineLinesPanel
                    fen={analysis.fen}
                    lines={analysis.lines}
                    depth={analysis.depth}
                    onPlayLine={analysis.playLine}
                  />
                )}
                {analysis.exploring && (
                  <div class="engine-takeback" id="reviewTakeback">
                    <Button variant="secondary" onClick={analysis.takeback}>
                      {t('game_review.engine.takeback')}
                    </Button>
                  </div>
                )}
              </div>
            )}

            <MoveList moves={moves} activeIndex={activeIndex} onSelect={goToIndex} />

            <div class="review-controls">
              <button
                class="review-nav-btn"
                id="reviewFirst"
                title={t('game_review.controls.first')}
                aria-label={t('game_review.controls.first')}
                disabled={atStart}
                onClick={goFirst}
              ><TransportIcon name="first" /></button>
              <button
                class="review-nav-btn"
                id="reviewPrev"
                title={t('game_review.controls.prev')}
                aria-label={t('game_review.controls.prev')}
                disabled={atStart}
                onClick={goPrev}
              ><TransportIcon name="prev" /></button>
              <button
                class="review-nav-btn"
                id="reviewPlayPause"
                title={isPlaying ? t('game_review.controls.pause') : t('game_review.controls.play')}
                aria-label={isPlaying ? t('game_review.controls.pause') : t('game_review.controls.play')}
                onClick={togglePlayPause}
              >
                <TransportIcon name={isPlaying ? 'pause' : 'play'} />
              </button>
              <button
                class="review-nav-btn"
                id="reviewNext"
                title={t('game_review.controls.next')}
                aria-label={t('game_review.controls.next')}
                disabled={atEnd}
                onClick={goNext}
              ><TransportIcon name="next" /></button>
              <button
                class="review-nav-btn"
                id="reviewLast"
                title={t('game_review.controls.last')}
                aria-label={t('game_review.controls.last')}
                disabled={atEnd}
                onClick={goLast}
              ><TransportIcon name="last" /></button>
              <button
                class="review-nav-btn"
                id="reviewFlip"
                title={t('game_review.flip_board')}
                aria-label={t('game_review.flip_board')}
                onClick={flipBoard}
              ><TransportIcon name="flip" /></button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
