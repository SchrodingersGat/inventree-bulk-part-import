import { getDetailUrl, ModelType } from '@inventreedb/ui';
import {
  Alert,
  Anchor,
  Badge,
  Button,
  Group,
  Pagination,
  Progress,
  SegmentedControl,
  Stack,
  Table,
  Text
} from '@mantine/core';
import { IconArrowLeft, IconRefresh } from '@tabler/icons-react';
import { useState } from 'react';

import { isImported } from './importParts';
import type { ImageUpload, ImportProgress, ImportResult } from './types';

const PAGE_SIZE = 50;

const STATUSES: Record<
  ImportResult['status'],
  { label: string; color: string }
> = {
  created: { label: 'Created', color: 'green' },
  updated: { label: 'Updated', color: 'blue' },
  unchanged: { label: 'Already up to date', color: 'gray' },
  changed: { label: 'Check again', color: 'orange' },
  failed: { label: 'Failed', color: 'red' },
  unknown: { label: 'No reply', color: 'orange' }
};

const UPLOAD_STATUSES: Record<ImageUpload['status'], string> = {
  waiting: 'Adding image',
  saved: 'Image added',
  exists: 'The existing image was kept',
  locked: 'The part is locked, so the image was not added',
  failed: 'Image not added'
};

/**
 * Display the progress of the import, and the result for each part.
 */
export function ImportResults({
  progress,
  uploads,
  busy,
  remaining,
  onStop,
  onReview,
  onReset
}: {
  progress: ImportProgress;
  // The image for each part key
  uploads: Record<string, ImageUpload>;
  // Set while failed images are sent again
  busy: boolean;
  // The number of rows which have not been imported
  remaining: number;
  onStop: () => void;
  onReview: () => void;
  onReset: () => void;
}) {
  const [filter, setFilter] = useState<string>('all');
  const [page, setPage] = useState<number>(1);

  const { total, running, stopping, results, error } = progress;
  const imported = results.filter(isImported);
  const failed = results.filter((result) => !isImported(result));

  const finished = results.filter(
    ({ part }) => uploads[part.key]?.status !== 'waiting'
  ).length;

  const visible =
    { all: results, imported, failed }[filter as 'all' | 'imported'] ?? results;
  const pageCount = Math.max(1, Math.ceil(visible.length / PAGE_SIZE));
  const currentPage = Math.min(page, pageCount);

  return (
    <Stack gap='sm'>
      <Group justify='space-between'>
        <Stack gap={0}>
          <Text fw={600}>
            {running
              ? 'Importing parts'
              : error
                ? 'Import stopped'
                : 'Import finished'}
          </Text>
          <Text size='sm' c='dimmed'>
            {imported.length} of {total} parts imported
            {failed.length > 0 && `, ${failed.length} to check`}
          </Text>
        </Stack>
        <Group gap='xs'>
          {running ? (
            <Button variant='default' disabled={stopping} onClick={onStop}>
              {stopping ? 'Stopping' : 'Stop'}
            </Button>
          ) : (
            <>
              <Button
                variant='default'
                disabled={busy}
                onClick={onReset}
                leftSection={<IconRefresh />}
              >
                Import another file
              </Button>
              {remaining > 0 && (
                <Button
                  disabled={busy}
                  onClick={onReview}
                  leftSection={<IconArrowLeft />}
                >
                  Review remaining rows
                </Button>
              )}
            </>
          )}
        </Group>
      </Group>

      <Progress
        aria-label='Import progress'
        value={total > 0 ? (finished / total) * 100 : 100}
        animated={running}
        color={failed.length > 0 ? 'orange' : 'green'}
      />

      {running && (
        <Text size='sm' c='dimmed'>
          Keep this page open until the import has finished.
        </Text>
      )}

      {error && (
        <Alert color='red' title='The import did not finish'>
          {error}
        </Alert>
      )}

      {!running && !error && failed.length > 0 && (
        <Alert color='orange' title='Some parts were not imported'>
          Nothing was saved for these parts. Review the remaining rows to fix
          them and try again.
        </Alert>
      )}

      <Group>
        <SegmentedControl
          size='xs'
          aria-label='Filter results'
          value={filter}
          onChange={(value) => {
            setFilter(value);
            setPage(1);
          }}
          data={[
            { value: 'all', label: `All (${results.length})` },
            { value: 'imported', label: `Imported (${imported.length})` },
            { value: 'failed', label: `To check (${failed.length})` }
          ]}
        />
      </Group>

      <Table.ScrollContainer minWidth={600}>
        <Table striped withTableBorder>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Line</Table.Th>
              <Table.Th>Result</Table.Th>
              <Table.Th>Part</Table.Th>
              <Table.Th>Details</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {visible
              .slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE)
              .map(({ part, status, pk, message }) => {
                const { ipn, name } = part.data;
                const title = [ipn, name].filter(Boolean).join(' | ');

                return (
                  <Table.Tr key={part.key}>
                    <Table.Td c='dimmed'>
                      {part.lines.slice(0, 3).join(', ')}
                      {part.lines.length > 3 && '...'}
                    </Table.Td>
                    <Table.Td>
                      <Badge
                        color={STATUSES[status].color}
                        variant='light'
                        miw='max-content'
                      >
                        {STATUSES[status].label}
                      </Badge>
                    </Table.Td>
                    <Table.Td style={{ wordBreak: 'break-word' }}>
                      {pk ? (
                        <Anchor
                          size='sm'
                          href={getDetailUrl(ModelType.part, pk, true)}
                          // The results are lost if this page is closed
                          target='_blank'
                        >
                          {title}
                        </Anchor>
                      ) : (
                        <Text size='sm'>{title}</Text>
                      )}
                    </Table.Td>
                    <Table.Td>
                      <Text size='sm'>{message}</Text>
                      {uploads[part.key] && (
                        <Text
                          size='sm'
                          c={
                            uploads[part.key].status === 'failed'
                              ? 'red'
                              : 'dimmed'
                          }
                        >
                          {UPLOAD_STATUSES[uploads[part.key].status]}
                        </Text>
                      )}
                    </Table.Td>
                  </Table.Tr>
                );
              })}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>

      {pageCount > 1 && (
        <Pagination total={pageCount} value={currentPage} onChange={setPage} />
      )}
    </Stack>
  );
}
