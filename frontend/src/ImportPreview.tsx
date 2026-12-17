import {
  Alert,
  Badge,
  Button,
  Checkbox,
  Group,
  Pagination,
  Stack,
  Table,
  Text
} from '@mantine/core';
import { IconArrowLeft, IconCircleCheck } from '@tabler/icons-react';
import { useMemo, useState } from 'react';

import { PartChanges } from './PartChanges';
import type { ImportField, PlannedPart, ReviewedImport } from './types';
import { countParts } from './utils';

const PAGE_SIZE = 50;

/**
 * Select which parts to import. Nothing is saved until the user confirms this.
 */
export function ImportPreview({
  reviewed,
  fields,
  onBack,
  onImport
}: {
  reviewed: ReviewedImport;
  fields: ImportField[];
  onBack: () => void;
  onImport: (parts: PlannedPart[]) => void;
}) {
  const { plan, parts } = reviewed;

  const [selected, setSelected] = useState<Set<string>>(
    () => new Set(parts.map(({ key }) => key))
  );
  const [page, setPage] = useState<number>(1);

  const labels = useMemo(
    () => Object.fromEntries(fields.map(({ key, label }) => [key, label])),
    [fields]
  );

  const selectedParts = parts.filter(({ key }) => selected.has(key));
  const createCount = selectedParts.filter(
    ({ action }) => action === 'create'
  ).length;
  const updateCount = selectedParts.length - createCount;

  // Only the companies which are used by the selected parts are created
  const usedCompanies = new Set(
    selectedParts.flatMap((part) =>
      [...part.manufacturer_parts, ...part.supplier_parts].map(
        ({ company }) => company
      )
    )
  );
  const newCompanies = plan.companies.filter(
    ({ key, action }) => action === 'create' && usedCompanies.has(key)
  );

  const imageCount = selectedParts.filter(
    ({ key }) => reviewed.images.get(key)?.image
  ).length;
  const imageProblems = selectedParts.filter(
    ({ key }) => reviewed.images.get(key)?.message
  ).length;

  const toggle = (key: string) =>
    setSelected((current) => {
      const next = new Set(current);

      if (!next.delete(key)) {
        next.add(key);
      }

      return next;
    });

  const pageCount = Math.max(1, Math.ceil(parts.length / PAGE_SIZE));

  return (
    <Stack gap='sm'>
      <Group justify='space-between'>
        <Stack gap={0}>
          <Text fw={600}>Select parts to import</Text>
          <Text size='sm' c='dimmed'>
            {selectedParts.length} of {countParts(parts.length)} selected
          </Text>
        </Stack>
        <Group gap='xs'>
          <Button
            variant='default'
            onClick={onBack}
            leftSection={<IconArrowLeft />}
          >
            Back to review
          </Button>
          <Button
            color='green'
            leftSection={<IconCircleCheck />}
            disabled={selectedParts.length === 0}
            onClick={() => onImport(selectedParts)}
          >
            Import selected parts ({selectedParts.length})
          </Button>
        </Group>
      </Group>

      <Alert color='blue' title='Nothing has been saved yet'>
        <Text size='sm'>
          The selected parts will be saved to InvenTree: {createCount} to
          create, {updateCount} to update. This cannot be undone.
        </Text>
        {newCompanies.length > 0 && (
          <Text size='sm'>
            New companies: {newCompanies.map(({ name }) => name).join(', ')}
          </Text>
        )}
        {imageCount > 0 && <Text size='sm'>Images to add: {imageCount}</Text>}
        {imageProblems > 0 && (
          <Text size='sm'>
            {countParts(imageProblems)} will be imported without an image, as it
            is missing, unclear or too large. Go back to the review to fix this.
          </Text>
        )}
      </Alert>

      <Table.ScrollContainer minWidth={900}>
        <Table striped withTableBorder verticalSpacing='xs'>
          <Table.Thead>
            <Table.Tr>
              <Table.Th w={40}>
                <Checkbox
                  aria-label='Select all parts'
                  checked={selectedParts.length === parts.length}
                  indeterminate={
                    selectedParts.length > 0 &&
                    selectedParts.length < parts.length
                  }
                  onChange={(event) =>
                    setSelected(
                      new Set(
                        event.currentTarget.checked
                          ? parts.map(({ key }) => key)
                          : []
                      )
                    )
                  }
                />
              </Table.Th>
              <Table.Th>Line</Table.Th>
              <Table.Th>Action</Table.Th>
              <Table.Th>Part</Table.Th>
              <Table.Th>What will happen</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {parts
              .slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)
              .map((part) => {
                const { ipn, name, revision } = part.data;
                const create = part.action === 'create';

                return (
                  <Table.Tr
                    key={part.key}
                    opacity={selected.has(part.key) ? undefined : 0.5}
                  >
                    <Table.Td>
                      <Checkbox
                        aria-label={`Select ${ipn || name}`}
                        checked={selected.has(part.key)}
                        onChange={() => toggle(part.key)}
                      />
                    </Table.Td>
                    <Table.Td c='dimmed'>
                      {part.lines.slice(0, 3).join(', ')}
                      {part.lines.length > 3 && '...'}
                    </Table.Td>
                    <Table.Td>
                      <Badge
                        color={create ? 'green' : 'blue'}
                        variant='light'
                        miw='max-content'
                      >
                        {create ? 'Create' : 'Update'}
                      </Badge>
                    </Table.Td>
                    <Table.Td maw={300} style={{ wordBreak: 'break-word' }}>
                      <Text size='sm' fw={600}>
                        {ipn || name}
                      </Text>
                      <Text size='xs' c='dimmed'>
                        {[ipn && name, revision && `Revision ${revision}`]
                          .filter(Boolean)
                          .join(', ')}
                      </Text>
                    </Table.Td>
                    <Table.Td miw={480} style={{ overflowWrap: 'anywhere' }}>
                      <PartChanges
                        part={part}
                        labels={labels}
                        match={reviewed.images.get(part.key)}
                      />
                    </Table.Td>
                  </Table.Tr>
                );
              })}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>

      {pageCount > 1 && (
        <Pagination total={pageCount} value={page} onChange={setPage} />
      )}
    </Stack>
  );
}
