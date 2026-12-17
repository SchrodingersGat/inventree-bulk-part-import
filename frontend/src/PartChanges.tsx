import { Badge, Stack, Table, Text } from '@mantine/core';
import type { ReactNode } from 'react';

import { ImageThumbnail } from './ImageThumbnail';
import type { ExistingPart, PartImage, PlannedPart } from './types';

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

const CHANGE_TYPES = {
  new: { label: 'New', color: 'green' },
  update: { label: 'Update', color: 'blue' },
  link: { label: 'Link', color: 'blue' }
};

export function ChangeRow({
  type,
  item,
  children
}: {
  // Not provided if this is not a change
  type?: keyof typeof CHANGE_TYPES;
  item: string;
  // The remaining table cells
  children: ReactNode;
}) {
  return (
    <Table.Tr>
      <Table.Td w={80}>
        {type && (
          <Badge
            size='sm'
            variant='light'
            color={CHANGE_TYPES[type].color}
            miw='max-content'
          >
            {CHANGE_TYPES[type].label}
          </Badge>
        )}
      </Table.Td>
      <Table.Td w={150} c='dimmed'>
        {item}
      </Table.Td>
      {children}
    </Table.Tr>
  );
}

/**
 * List what will happen to a single part.
 */
export function PartChanges({
  part,
  labels,
  match,
  selectImage
}: {
  part: PlannedPart;
  labels: Record<string, string>;
  match?: PartImage;
  // Allows the user to select a different image
  selectImage?: ReactNode;
}) {
  if (part.action === 'skip') {
    return null;
  }

  const manufacturerParts = part.manufacturer_parts.filter(
    ({ action }) => action !== 'none'
  );
  const supplierParts = part.supplier_parts.filter(
    ({ action }) => action !== 'none'
  );
  const hasChanges =
    part.action === 'create' ||
    !!match?.image ||
    !!selectImage ||
    part.changes.length + manufacturerParts.length + supplierParts.length > 0;

  return (
    <Stack gap={4}>
      {part.part && (
        <Text size='xs' c='dimmed'>
          Existing part: {describePart(part.part)}
        </Text>
      )}
      {hasChanges && (
        <Table
          aria-label='Changes to this part'
          withTableBorder
          fz='sm'
          verticalSpacing={4}
          horizontalSpacing='xs'
          bg='var(--mantine-color-body)'
        >
          <Table.Tbody>
            {part.action === 'create' && (
              <ChangeRow type='new' item='Part'>
                <Table.Td c={part.data.category ? undefined : 'dimmed'}>
                  {part.data.category ?? 'No category'}
                </Table.Td>
                <Table.Td c={part.data.description ? undefined : 'dimmed'}>
                  {part.data.description ?? 'No description'}
                </Table.Td>
              </ChangeRow>
            )}
            {part.changes.map((change) => (
              <ChangeRow
                key={change.field}
                type='update'
                item={labels[change.field] ?? change.field}
              >
                <Table.Td c='dimmed' td='line-through'>
                  {formatValue(change.old)}
                </Table.Td>
                <Table.Td>{formatValue(change.new)}</Table.Td>
              </ChangeRow>
            ))}
            {manufacturerParts.map(({ manufacturer, MPN }) => (
              <ChangeRow
                key={`manufacturer-${manufacturer}-${MPN}`}
                type='new'
                item='Manufacturer part'
              >
                <Table.Td>{manufacturer}</Table.Td>
                <Table.Td>{MPN}</Table.Td>
              </ChangeRow>
            ))}
            {supplierParts.map(({ supplier, SKU, action }) => (
              <ChangeRow
                key={`supplier-${supplier}-${SKU}`}
                type={action === 'link' ? 'link' : 'new'}
                item='Supplier part'
              >
                <Table.Td>{supplier}</Table.Td>
                <Table.Td>
                  {SKU}
                  {action === 'link' && (
                    <Text size='xs' c='dimmed'>
                      Linked to its manufacturer part
                    </Text>
                  )}
                </Table.Td>
              </ChangeRow>
            ))}
            {(match?.image || selectImage) && (
              <ChangeRow type={match?.image ? 'new' : undefined} item='Image'>
                <Table.Td>
                  {match?.image && <ImageThumbnail image={match.image} />}
                </Table.Td>
                <Table.Td>{selectImage ?? match?.image?.id}</Table.Td>
              </ChangeRow>
            )}
          </Table.Tbody>
        </Table>
      )}
      {match?.message && (
        <Text size='sm' c={PROBLEM_COLORS.warning}>
          Image: {match.message}
        </Text>
      )}
      {match?.blocked && (
        <Text size='sm' c='dimmed'>
          Image: {match.blocked}
        </Text>
      )}
      {part.problems.map((problem, index) => (
        <Text key={index} size='sm' c={PROBLEM_COLORS[problem.level]}>
          {problem.field && `${labels[problem.field] ?? problem.field}: `}
          {problem.message}
        </Text>
      ))}
    </Stack>
  );
}
