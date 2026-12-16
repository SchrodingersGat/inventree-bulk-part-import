import { Stack, Text } from '@mantine/core';

import type { ExistingPart, PlannedPart } from './types';

const PROBLEM_COLORS = {
  error: 'red',
  decision: 'orange',
  warning: 'yellow.8'
};

export function describePart(part: ExistingPart): string {
  const name = [part.IPN, part.name].filter(Boolean).join(' | ');
  const revision = part.revision ? `revision ${part.revision}` : 'no revision';

  return `${name} (${revision}${part.active ? '' : ', inactive'}, #${part.pk})`;
}

function formatValue(value: string | boolean): string {
  if (typeof value === 'boolean') {
    return value ? 'Yes' : 'No';
  }

  return value || '(blank)';
}

/**
 * List what will happen to a single part.
 */
export function PartChanges({
  part,
  labels
}: {
  part: PlannedPart;
  labels: Record<string, string>;
}) {
  if (part.action === 'skip') {
    return null;
  }

  return (
    <Stack gap={2}>
      {part.part && (
        <Text size='xs' c='dimmed'>
          Existing part: {describePart(part.part)}
        </Text>
      )}
      {part.action === 'create' && (
        <Text size='sm'>
          New part in {part.data.category ?? 'no category'}
          {part.data.description && `: ${part.data.description}`}
        </Text>
      )}
      {part.changes.map((change) => (
        <Text key={change.field} size='sm'>
          {labels[change.field] ?? change.field}:{' '}
          <Text span c='dimmed' td='line-through'>
            {formatValue(change.old)}
          </Text>{' '}
          {formatValue(change.new)}
        </Text>
      ))}
      {part.manufacturer_parts
        .filter(({ action }) => action !== 'none')
        .map(({ manufacturer, MPN }) => (
          <Text key={`${manufacturer}-${MPN}`} size='sm'>
            New manufacturer part: {manufacturer}, {MPN}
          </Text>
        ))}
      {part.supplier_parts
        .filter(({ action }) => action !== 'none')
        .map(({ supplier, SKU, action }) => (
          <Text key={`${supplier}-${SKU}`} size='sm'>
            {action === 'link'
              ? 'Link supplier part to its manufacturer part'
              : 'New supplier part'}
            : {supplier}, {SKU}
          </Text>
        ))}
      {part.problems.map((problem, index) => (
        <Text key={index} size='sm' c={PROBLEM_COLORS[problem.level]}>
          {problem.field && `${labels[problem.field] ?? problem.field}: `}
          {problem.message}
        </Text>
      ))}
    </Stack>
  );
}
