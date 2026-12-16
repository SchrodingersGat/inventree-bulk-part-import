const MAX_LINES_LISTED = 10;

/**
 * Describe a list of line numbers, e.g. 'Lines 2, 3 and 10 more'.
 */
export function describeLines(lines: number[]): string {
  if (lines.length === 0) {
    return '';
  }

  const listed = lines.slice(0, MAX_LINES_LISTED).join(', ');
  const extra = lines.length - MAX_LINES_LISTED;

  return `${lines.length === 1 ? 'Line' : 'Lines'} ${listed}${
    extra > 0 ? ` and ${extra} more` : ''
  }`;
}

/**
 * Collect every message from a (possibly nested) API error response.
 */
function collectMessages(data: any): string[] {
  if (typeof data === 'string') {
    return [data];
  }

  if (data && typeof data === 'object') {
    return Object.values(data).flatMap(collectMessages);
  }

  return [];
}

/**
 * Extract a message from a failed request.
 */
export function getErrorMessage(error: any, fallback: string): string {
  const status = error?.response?.status;

  if (status === 413) {
    return 'The file is larger than the server allows';
  }

  if (error?.code === 'ECONNABORTED') {
    return 'The server took too long to respond';
  }

  // Other responses may be an entire web page
  if (status >= 400 && status < 500) {
    const messages = [...new Set(collectMessages(error.response.data))];
    const message = messages.slice(0, 3).join(' ');

    if (message && message.length < 500) {
      return message;
    }
  }

  return fallback;
}

/**
 * Describe a number of rows, e.g. '1 row'.
 */
export function countRows(count: number): string {
  return count === 1 ? '1 row' : `${count} rows`;
}

/**
 * Describe a number of parts, e.g. '1 part'.
 */
export function countParts(count: number): string {
  return count === 1 ? '1 part' : `${count} parts`;
}
