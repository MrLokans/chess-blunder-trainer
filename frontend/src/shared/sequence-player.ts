import { Chessground } from '@vendor/chessground';
import { boardAnimation } from './motion';

interface ChessgroundApi {
  set(config: Record<string, unknown>): void;
  destroy(): void;
}

interface MoveResult {
  from: string;
  to: string;
}

interface StepResult {
  fen: string;
  lastMove: MoveResult | null;
}

export class MoveSequence {
  private _moves: string[];
  private _index = -1;
  private _game!: ChessInstance;

  constructor(moves: string[]) {
    this._moves = moves;
    this._rebuildTo(-1);
  }

  get currentIndex(): number { return this._index; }
  get length(): number { return this._moves.length; }
  get fen(): string { return this._game.fen(); }
  get isAtStart(): boolean { return this._index < 0; }
  get isAtEnd(): boolean { return this._index >= this._moves.length - 1; }

  get lastMove(): MoveResult | null {
    const hist = this._game.history({ verbose: true });
    if (hist.length === 0) return null;
    const last = hist[hist.length - 1];
    if (!last) return null;
    return { from: last.from, to: last.to };
  }

  stepForward(): StepResult | null {
    if (this.isAtEnd) return null;
    this._index++;
    const moveSan = this._moves[this._index];
    if (!moveSan) return null;
    const move = this._game.move(moveSan);
    if (!move) return null;
    return { fen: this.fen, lastMove: { from: move.from, to: move.to } };
  }

  stepBack(): StepResult | null {
    if (this.isAtStart) return null;
    this._game.undo();
    this._index--;
    return { fen: this.fen, lastMove: this.lastMove };
  }

  goTo(index: number): void {
    if (index < -1 || index >= this._moves.length) return;
    this._rebuildTo(index);
  }

  goToStart(): void { this._rebuildTo(-1); }

  goToEnd(): void { this._rebuildTo(this._moves.length - 1); }

  private _rebuildTo(targetIndex: number): void {
    this._game = new Chess();
    this._index = -1;
    for (let i = 0; i <= targetIndex && i < this._moves.length; i++) {
      const moveSan = this._moves[i];
      if (!moveSan) break;
      const move = this._game.move(moveSan);
      if (!move) break;
      this._index = i;
    }
  }
}

export class ReadOnlyBoard {
  private _el: HTMLElement;
  private _cg: ChessgroundApi | null;

  constructor(containerEl: HTMLElement, { orientation, fen }: { orientation: string; fen: string }) {
    this._el = containerEl;
    this._cg = Chessground(this._el, {
      fen,
      orientation,
      coordinates: false,
      animation: boardAnimation(150),
      movable: { free: false, color: undefined },
      draggable: { enabled: false },
      highlight: { lastMove: true, check: true },
      premovable: { enabled: false },
      drawable: { enabled: false },
    });
  }

  setPosition(fen: string, lastMove: MoveResult | null): void {
    this._cg?.set({
      fen,
      lastMove: lastMove ? [lastMove.from, lastMove.to] : undefined,
    });
  }

  setOrientation(color: string): void {
    this._cg?.set({ orientation: color });
  }

  destroy(): void {
    if (this._cg) {
      this._cg.destroy();
      this._cg = null;
    }
  }
}

export class PlaybackController {
  private _speed: number;
  private _onTick: () => void;
  private _intervalId: ReturnType<typeof setInterval> | null = null;

  constructor({ speed, onTick }: { speed: number; onTick: () => void }) {
    this._speed = speed;
    this._onTick = onTick;
  }

  get isPlaying(): boolean { return this._intervalId !== null; }

  play(): void {
    if (this._intervalId) return;
    this._intervalId = setInterval(() => {
      this._onTick();
    }, this._speed);
  }

  pause(): void {
    if (this._intervalId) {
      clearInterval(this._intervalId);
      this._intervalId = null;
    }
  }

  toggle(): void {
    if (this.isPlaying) { this.pause(); } else { this.play(); }
  }

  destroy(): void {
    this.pause();
  }
}

export default class SequencePlayer {
  private _containerEl: HTMLElement;
  private _boardEl!: HTMLElement;
  private _sequence: MoveSequence;
  private _board: ReadOnlyBoard;
  private _playback: PlaybackController;

  private _btnStart?: HTMLButtonElement;
  private _btnBack?: HTMLButtonElement;
  private _btnPlay?: HTMLButtonElement;
  private _btnForward?: HTMLButtonElement;
  private _btnEnd?: HTMLButtonElement;
  private _statusEl?: HTMLElement;

  constructor(containerEl: HTMLElement, moves: string[], { orientation }: { orientation: string }) {
    this._containerEl = containerEl;

    this._containerEl.innerHTML = '';
    this._containerEl.classList.add('sequence-player');

    this._boardEl = document.createElement('div');
    this._boardEl.className = 'sequence-player-board';
    this._containerEl.appendChild(this._boardEl);

    this._sequence = new MoveSequence(moves);
    this._board = new ReadOnlyBoard(this._boardEl, {
      orientation,
      fen: this._sequence.fen,
    });

    this._playback = new PlaybackController({
      speed: 1000,
      onTick: () => { this._onTick(); },
    });

    this._buildControls();
    this._buildStatus();
    this._updateControls();
  }

  destroy(): void {
    this._playback.destroy();
    this._board.destroy();
    this._containerEl.innerHTML = '';
    this._containerEl.classList.remove('sequence-player');
  }

  private _buildControls(): void {
    const bar = document.createElement('div');
    bar.className = 'sequence-player-controls';

    const btn = (labelKey: string, icon: string, handler: () => void): HTMLButtonElement => {
      const b = document.createElement('button');
      b.type = 'button';
      b.title = t(labelKey);
      b.textContent = icon;
      b.addEventListener('click', handler);
      return b;
    };

    this._btnStart = btn('traps.player.go_start', '\u23EE', () => { this._goToStart(); });
    this._btnBack = btn('traps.player.step_back', '\u25C0', () => { this._stepBack(); });
    this._btnPlay = btn('traps.player.play', '\u25B6', () => { this._togglePlay(); });
    this._btnForward = btn('traps.player.step_forward', '\u25B6', () => { this._stepForward(); });
    this._btnEnd = btn('traps.player.go_end', '\u23ED', () => { this._goToEnd(); });

    bar.append(this._btnStart, this._btnBack, this._btnPlay, this._btnForward, this._btnEnd);
    this._containerEl.appendChild(bar);
  }

  private _buildStatus(): void {
    this._statusEl = document.createElement('div');
    this._statusEl.className = 'sequence-player-status';
    this._containerEl.appendChild(this._statusEl);
  }

  private _onTick(): void {
    if (this._sequence.isAtEnd) {
      this._playback.pause();
      this._updateControls();
      return;
    }
    this._stepForward();
  }

  private _stepForward(): void {
    const result = this._sequence.stepForward();
    if (!result) return;
    this._board.setPosition(result.fen, result.lastMove);
    this._updateControls();
  }

  private _stepBack(): void {
    this._playback.pause();
    const result = this._sequence.stepBack();
    if (!result) return;
    this._board.setPosition(this._sequence.fen, result.lastMove);
    this._updateControls();
  }

  private _goToStart(): void {
    this._playback.pause();
    this._sequence.goToStart();
    this._board.setPosition(this._sequence.fen, null);
    this._updateControls();
  }

  private _goToEnd(): void {
    this._playback.pause();
    this._sequence.goToEnd();
    this._board.setPosition(this._sequence.fen, this._sequence.lastMove);
    this._updateControls();
  }

  private _togglePlay(): void {
    if (this._sequence.isAtEnd) {
      this._sequence.goToStart();
      this._board.setPosition(this._sequence.fen, null);
    }
    this._playback.toggle();
    this._updateControls();
  }

  private _updateControls(): void {
    if (!this._btnPlay) return;

    const atStart = this._sequence.isAtStart;
    const atEnd = this._sequence.isAtEnd;
    const playing = this._playback.isPlaying;

    if (this._btnStart) this._btnStart.disabled = atStart;
    if (this._btnBack) this._btnBack.disabled = atStart;
    if (this._btnForward) this._btnForward.disabled = atEnd;
    if (this._btnEnd) this._btnEnd.disabled = atEnd;

    this._btnPlay.textContent = playing ? '\u23F8' : '\u25B6';
    this._btnPlay.title = playing ? t('traps.player.pause') : t('traps.player.play');

    if (this._statusEl) {
      const current = this._sequence.currentIndex + 1;
      const total = this._sequence.length;
      this._statusEl.textContent = total > 0
        ? t('traps.player.move_counter').replace('{current}', String(current)).replace('{total}', String(total))
        : '';
    }
  }
}
