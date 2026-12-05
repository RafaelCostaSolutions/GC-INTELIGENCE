/**
 * Explicitly local-only persistence for modules that do not yet have a reviewed
 * REST contract. This helper never performs network requests and always rejects,
 * so callers must keep the feature in demo/session-only mode.
 */
export async function demoOnly<T = never>(
  operation: string,
  _args: Record<string, unknown>,
): Promise<T> {
  throw new Error(
    `Operação "${operation}" ainda não possui endpoint REST integrado. Os dados permanecem apenas nesta sessão.`,
  );
}
