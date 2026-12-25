import type { HighlightMap } from './highlights';

const FILES = 'abcdefgh';

// chess.js only generates moves for the side to move, so defence is checked by playing the capture and looking for a recapture.
function findHangingPieces(gameObj: ChessInstance): string[] {
  const hanging = new Set<string>();
  for (const capture of gameObj.moves({ verbose: true })) {
    if (!gameObj.get(capture.to)) continue;
    const testGame = new Chess(gameObj.fen());
    testGame.move(capture);
    if (!testGame.moves({ verbose: true }).some(reply => reply.to === capture.to)) {
      hanging.add(capture.to);
    }
  }
  return [...hanging];
}

function findKingInCheck(gameObj: ChessInstance): string | null {
  if (gameObj.in_check()) {
    const turnColor = gameObj.turn();
    for (let f = 0; f < 8; f++) {
      for (let r = 1; r <= 8; r++) {
        const sq = (FILES[f] ?? '') + String(r);
        const piece = gameObj.get(sq);
        if (piece && piece.type === 'k' && piece.color === turnColor) {
          return sq;
        }
      }
    }
  }
  return null;
}

function findCheckableKing(gameObj: ChessInstance): string | null {
  const moves = gameObj.moves({ verbose: true });
  for (const move of moves) {
    const testGame = new Chess(gameObj.fen());
    testGame.move(move);
    if (testGame.in_check()) {
      const oppColor = gameObj.turn() === 'w' ? 'b' : 'w';
      for (let f = 0; f < 8; f++) {
        for (let r = 1; r <= 8; r++) {
          const sq = (FILES[f] ?? '') + String(r);
          const piece = testGame.get(sq);
          if (piece && piece.type === 'k' && piece.color === oppColor) {
            return sq;
          }
        }
      }
    }
  }
  return null;
}

export function buildThreatHighlights(game: ChessInstance | null, showThreats: boolean): HighlightMap {
  const highlights: HighlightMap = new Map();
  if (!showThreats || !game) return highlights;

  const hanging = findHangingPieces(game);
  for (const sq of hanging) {
    highlights.set(sq, 'highlight-hanging');
  }

  const kingInCheck = findKingInCheck(game);
  if (kingInCheck) {
    highlights.set(kingInCheck, 'highlight-king-danger');
  }

  const checkableKing = findCheckableKing(game);
  if (checkableKing && checkableKing !== kingInCheck) {
    highlights.set(checkableKing, 'highlight-checking');
  }

  return highlights;
}
