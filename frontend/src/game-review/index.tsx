import { mountIsland } from '../shared/mount-island';
import { GameReviewApp } from './GameReviewApp';

function getGameId(): string | null {
  const path = window.location.pathname;
  const match = path.match(/^\/game\/(.+)$/);
  return match?.[1] ? decodeURIComponent(match[1]) : null;
}

function getStartPly(): number | null {
  const params = new URLSearchParams(window.location.search);
  const ply = params.get('ply');
  return ply ? parseInt(ply, 10) : null;
}

mountIsland('game-review-root', <GameReviewApp gameId={getGameId()} startPly={getStartPly()} />);
