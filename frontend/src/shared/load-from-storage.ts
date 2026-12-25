export function loadFromStorage(key: string, defaults: readonly string[]): string[] {
  const stored = localStorage.getItem(key);
  if (!stored) return [...defaults];

  try {
    const parsed: unknown = JSON.parse(stored);
    return Array.isArray(parsed) ? (parsed as string[]) : [...defaults];
  } catch {
    return [...defaults];
  }
}
