export function extractErrorMessage(data: unknown, fallback: string): string {
  if (!data || typeof data !== 'object' || !('detail' in data)) return fallback;

  const { detail } = data;
  if (typeof detail === 'string') return detail.trim() || fallback;
  if (!Array.isArray(detail)) return fallback;

  const messages = detail.flatMap((item: unknown) => {
    if (!item || typeof item !== 'object' || !('msg' in item) || typeof item.msg !== 'string') return [];
    const message = item.msg.trim();
    return message ? [message] : [];
  });
  return messages.join('. ') || fallback;
}
