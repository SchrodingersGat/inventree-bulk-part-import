import type { InvenTreePluginContext } from '@inventreedb/ui';

import type {
  ImportPlan,
  ImportResult,
  PlannedPart,
  PlanRow,
  ReviewState
} from './types';
import { getErrorMessage } from './utils';

const IMPORT_URL = '/plugin/bulk-part-import/import/';
const IMPORT_TIMEOUT = 90 * 1000;

// The server accepts up to 25, but a smaller number gives smoother progress
const BATCH_SIZE = 10;

/**
 * Return the request options which are used for both the plan and the import.
 */
export function getPlanOptions(review: ReviewState) {
  return {
    category: review.category?.pk ?? null,
    manufacturers: review.manufacturers,
    suppliers: review.suppliers
  };
}

/**
 * Import the parts in small batches, one after the other.
 *
 * Returns an error message if the import ended early.
 */
export async function importParts({
  context,
  plan,
  parts,
  rows,
  review,
  shouldStop,
  onResults
}: {
  context: InvenTreePluginContext;
  plan: ImportPlan;
  parts: PlannedPart[];
  rows: PlanRow[];
  review: ReviewState;
  shouldStop: () => boolean;
  onResults: (results: ImportResult[]) => void;
}): Promise<string | null> {
  for (let start = 0; start < parts.length; start += BATCH_SIZE) {
    if (shouldStop()) {
      return 'The import was stopped. Parts which were not attempted are still in the review.';
    }

    const batch = parts.slice(start, start + BATCH_SIZE);
    const lines = new Set(batch.flatMap((part) => part.lines));

    try {
      const response = await context.api.post(
        IMPORT_URL,
        {
          ...getPlanOptions(review),
          rows: rows.filter(({ line }) => lines.has(line)),
          approved: batch.map(({ key, fingerprint }) => ({ key, fingerprint })),
          part_decisions: batch
            .filter(({ key }) => review.parts[key])
            .map(({ key }) => ({ key, ...review.parts[key] })),
          company_decisions: plan.companies
            .filter(
              (company) =>
                review.companies[company.key] &&
                company.lines.some((line) => lines.has(line))
            )
            .map(({ key, roles }) => ({
              key,
              ...review.companies[key],
              roles
            }))
        },
        { timeout: IMPORT_TIMEOUT }
      );

      const byKey = new Map(batch.map((part) => [part.key, part]));

      onResults(
        response.data.results.map((result: any) => ({
          part: byKey.get(result.key),
          status: result.status,
          pk: result.part,
          message: result.message
        }))
      );
    } catch (error: any) {
      const message = getErrorMessage(
        error,
        'The server did not return a result'
      );

      onResults(
        batch.map((part) => ({ part, status: 'unknown', pk: null, message }))
      );

      return `${message}. The import has stopped, and some parts may have been saved. Review the remaining rows to see what is left. It is safe to try again, as nothing is created twice.`;
    }
  }

  return null;
}
