import { describe, test, expect } from 'vitest';
import { render, screen } from '@testing-library/preact';
import { Badge } from '../../src/components/primitives/Badge';

describe('Badge', () => {

  test('default variant is neutral', () => {
    render(<Badge>X</Badge>);
    expect(screen.getByText('X').className).toContain('badge--neutral');
  });

  test.each(['primary', 'info', 'warning', 'danger', 'neutral'] as const)(
    'applies %s variant class',
    (variant) => {
      render(<Badge variant={variant}>X</Badge>);
      expect(screen.getByText('X').className).toContain(`badge--${variant}`);
    },
  );

});
