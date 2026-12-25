import { useMemo, useContext } from 'preact/hooks';
import { TrainerContext } from '../context';
import {
  buildBlunderHighlight, buildBestMoveHighlight, buildUserMoveHighlight,
  buildTacticalHighlights,
} from '../highlights';
import type { BoardArrow } from '../../shared/board-visuals';
import type { HighlightMap } from '../../shared/highlights';
import { mergeHighlights } from '../../shared/highlights';
import { buildThreatHighlights } from '../../shared/threats';

interface BoardStateResult {
  highlights: HighlightMap;
  arrows: BoardArrow[];
}

export function useBoardState(
  game: ChessInstance | null,
  showArrows: boolean,
  showThreats: boolean,
  showTactics: boolean,
  userMoveUci: string | null,
): BoardStateResult {
  const { state } = useContext(TrainerContext);
  const { puzzle, bestRevealed, fen } = state;

  const highlights = useMemo((): HighlightMap => {
    const maps: HighlightMap[] = [buildBlunderHighlight(puzzle)];

    if (bestRevealed) {
      maps.push(buildBestMoveHighlight(puzzle));
    }

    if (showThreats && game) {
      maps.push(buildThreatHighlights(game));
    }

    if (showTactics && bestRevealed) {
      maps.push(buildTacticalHighlights(puzzle, game));
    }

    if (userMoveUci) {
      maps.push(buildUserMoveHighlight(userMoveUci));
    }

    return mergeHighlights(...maps);
  }, [puzzle, bestRevealed, fen, game, showThreats, showTactics, userMoveUci]);

  const arrows = useMemo((): BoardArrow[] => {
    if (!showArrows || !puzzle) return [];
    const result: BoardArrow[] = [];

    if (puzzle.blunder_uci && puzzle.blunder_uci.length >= 4) {
      result.push({
        from: puzzle.blunder_uci.slice(0, 2),
        to: puzzle.blunder_uci.slice(2, 4),
        color: 'red',
      });
    }

    if (bestRevealed && puzzle.best_move_uci && puzzle.best_move_uci.length >= 4) {
      result.push({
        from: puzzle.best_move_uci.slice(0, 2),
        to: puzzle.best_move_uci.slice(2, 4),
        color: 'green',
      });
    }

    return result;
  }, [showArrows, puzzle, bestRevealed]);

  return { highlights, arrows };
}
