import { useEffect } from 'preact/hooks';
import { client } from '../../shared/api';
import { applyBoardTheme, applyPieceSet } from '../../shared/board-theme';

export function useBoardSettings(): void {
  useEffect(() => {
    async function load(): Promise<void> {
      try {
        const data = await client.settings.getBoard();
        applyBoardTheme(data.board_light, data.board_dark);
        applyPieceSet(data.piece_set);
      } catch (err) {
        console.error('Failed to load board settings:', err);
      }
    }
    void load();
  }, []);
}
