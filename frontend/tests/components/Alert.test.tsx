import { describe, test, expect } from 'vitest';
import { render, screen } from '@testing-library/preact';
import { Alert } from '../../src/components/feedback/Alert';

describe('Alert', () => {
  test('renders nothing when message is null', () => {
    const { container } = render(<Alert type="error" message={null} />);
    expect(container.innerHTML).toBe('');
  });

  test('renders nothing when message is empty string', () => {
    const { container } = render(<Alert type="error" message="" />);
    expect(container.innerHTML).toBe('');
  });

  test('renders error alert with message', () => {
    render(<Alert type="error" message="Something went wrong" />);
    const alert = screen.getByRole('alert');
    expect(alert).toBeDefined();
    expect(alert.textContent).toBe('Something went wrong');
    expect(alert.className).toContain('alert-error');
  });

  test('renders success alert with message', () => {
    render(<Alert type="success" message="Saved!" />);
    const alert = screen.getByRole('alert');
    expect(alert.textContent).toBe('Saved!');
    expect(alert.className).toContain('alert-success');
  });

  test('omits aria-live by default so role=alert keeps its implicit behavior', () => {
    render(<Alert type="error" message="x" />);
    expect(screen.getByRole('alert').getAttribute('aria-live')).toBeNull();
  });

  test('live prop softens the live region to polite', () => {
    render(<Alert type="error" message="x" live="polite" />);
    expect(screen.getByRole('alert').getAttribute('aria-live')).toBe('polite');
  });
});
