import { describe, it, expect } from 'vitest';
import { render } from '@testing-library/preact';
import { EvalBar } from '../../src/trainer/components/EvalBar';

describe('EvalBar', () => {
  it.each([
    [0, '+0.0', '50%'],
    [150, '+1.5', '65%'],
    // The bar follows the player, not White: puzzles store evals from the mover's side.
    [200, '+2.0', '70%'],
    [-200, '-2.0', '30%'],
    [9999, '+100.0', '100%'],
    [10000, '+M', '100%'],
  ])('cp %i reads %s and fills %s', (cp, text, height) => {
    const { container } = render(<EvalBar cp={cp} />);
    expect(container.querySelector('.eval-value')?.textContent).toBe(text);
    expect((container.querySelector('.eval-bar-fill') as HTMLElement).style.height).toBe(height);
  });
});
