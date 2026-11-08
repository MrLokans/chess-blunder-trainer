// Real demo-DB game: King's Knight Opening, move 6. 6. Nc3 (+2.09) was played; 6. Qd8 was mate.
const START = 'rnb1kbnr/ppp2ppp/2q5/4p1B1/4P3/5N2/PPP2PPP/RN1QKB1R';
const LINES = {
  miss: [['b1', 'c3']],
  best: [['d1', 'd8']],
};
const EVAL_BEFORE = 'M1';
const EVAL_AFTER = { miss: '+2.09', best: 'Mate' };

const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');

function squarePos(sq) {
  const file = sq.charCodeAt(0) - 97;
  const rank = Number(sq[1]);
  return { left: `${file * 12.5}%`, top: `${(8 - rank) * 12.5}%` };
}

function parsePlacement(placement) {
  const pieces = {};
  placement.split('/').forEach((row, r) => {
    let file = 0;
    for (const ch of row) {
      if (/\d/.test(ch)) { file += Number(ch); continue; }
      const color = ch === ch.toUpperCase() ? 'w' : 'b';
      pieces[String.fromCharCode(97 + file) + (8 - r)] = color + ch.toUpperCase();
      file += 1;
    }
  });
  return pieces;
}

class Board {
  constructor(el) {
    this.el = el;
    this.squares = {};
    // The HTML ships the final position for no-JS visitors; rebuild it so pieces can move.
    el.replaceChildren();
    for (let r = 8; r >= 1; r--) {
      for (let f = 0; f < 8; f++) {
        const sq = String.fromCharCode(97 + f) + r;
        const cell = document.createElement('div');
        cell.className = 'sq ' + ((f + r) % 2 ? 'light' : 'dark');
        el.append(cell);
        this.squares[sq] = cell;
      }
    }
    this.layer = document.createElement('div');
    this.layer.className = 'pieces';
    el.append(this.layer);
  }

  set(placement) {
    this.layer.replaceChildren();
    this.at = {};
    for (const [sq, code] of Object.entries(parsePlacement(placement))) {
      const img = document.createElement('img');
      img.src = `pieces/${code}.svg`;
      img.alt = '';
      img.className = 'piece';
      Object.assign(img.style, squarePos(sq));
      this.layer.append(img);
      this.at[sq] = img;
    }
    Object.values(this.squares).forEach((s) => s.classList.remove('hl'));
  }

  move(from, to) {
    const piece = this.at[from];
    const captured = this.at[to];
    this.squares[from].classList.add('hl');
    this.squares[to].classList.add('hl');
    Object.assign(piece.style, squarePos(to));
    if (captured) captured.classList.add('taken');
    delete this.at[from];
    this.at[to] = piece;
  }
}

function init() {
  const boards = {};
  const evals = {};
  for (const kind of Object.keys(LINES)) {
    boards[kind] = new Board(document.querySelector(`[data-board="${kind}"]`));
    evals[kind] = document.querySelector(`[data-eval="${kind}"]`);
  }
  const hero = document.querySelector('.hero');
  const toggle = document.querySelector('.replay-toggle');
  let timers = [];
  let paused = false;
  let visible = true;

  const later = (ms, fn) => timers.push(setTimeout(fn, ms));
  const stop = () => { timers.forEach(clearTimeout); timers = []; };

  function settle(kind) {
    evals[kind].textContent = EVAL_AFTER[kind];
    evals[kind].classList.add('settled');
  }

  function showFinal() {
    stop();
    hero.classList.add('static');
    for (const kind of Object.keys(LINES)) {
      boards[kind].set(START);
      LINES[kind].forEach(([f, t]) => boards[kind].move(f, t));
      settle(kind);
    }
  }

  function play() {
    stop();
    hero.classList.remove('static', 'fading');
    for (const kind of Object.keys(LINES)) {
      boards[kind].set(START);
      evals[kind].textContent = EVAL_BEFORE;
      evals[kind].classList.remove('settled');
    }
    later(900, () => boards.miss.move('b1', 'c3'));
    later(1700, () => settle('miss'));
    later(2700, () => boards.best.move('d1', 'd8'));
    later(3400, () => settle('best'));
    later(8200, () => hero.classList.add('fading'));
    later(8600, play);
  }

  function sync() {
    if (reduceMotion.matches || paused || !visible) showFinal();
    else play();
  }

  toggle.hidden = reduceMotion.matches;
  toggle.addEventListener('click', () => {
    paused = !paused;
    toggle.setAttribute('aria-pressed', String(paused));
    toggle.textContent = paused ? 'Play replay' : 'Pause replay';
    sync();
  });
  reduceMotion.addEventListener('change', () => {
    toggle.hidden = reduceMotion.matches;
    sync();
  });
  new IntersectionObserver(([entry]) => {
    if (entry.isIntersecting === visible) return;
    visible = entry.isIntersecting;
    sync();
  }).observe(hero);

  sync();
}

function initCopy() {
  document.querySelectorAll('[data-copy]').forEach((btn) => {
    const status = btn.parentElement.querySelector('.copy-status');
    let reset;
    btn.addEventListener('click', async () => {
      clearTimeout(reset);
      try {
        await navigator.clipboard.writeText(btn.dataset.copy);
        status.textContent = 'Copied to clipboard.';
        btn.classList.add('copied');
      } catch {
        status.textContent = 'Copy failed. Select the command and copy it manually.';
      }
      reset = setTimeout(() => {
        status.textContent = '';
        btn.classList.remove('copied');
      }, 2500);
    });
  });
}

init();
initCopy();
