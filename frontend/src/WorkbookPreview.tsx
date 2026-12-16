import {
  Alert,
  Button,
  Group,
  List,
  Pagination,
  Select,
  Stack,
  Table,
  Text
} from '@mantine/core';
import { useMemo, useState } from 'react';

import type { Workbook, WorkbookColumn } from './types';

const PAGE_SIZE = 50;
const MAX_LINES_LISTED = 10;

function columnName(column: WorkbookColumn): string {
  return column.header || `Column ${column.index + 1}`;
}

function describeLines(lines: number[]): string {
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
 * Display the contents of a workbook, and select how each column is imported.
 */
export function WorkbookPreview({
  workbook,
  onReset
}: {
  workbook: Workbook;
  onReset: () => void;
}) {
  // The selected field for each column, starting with the suggestions
  const [fields, setFields] = useState<(string | null)[]>(() =>
    workbook.columns.map((column) => column.field)
  );
  const [page, setPage] = useState<number>(1);

  const options = useMemo(
    () => workbook.fields.map(({ key, label }) => ({ value: key, label })),
    [workbook]
  );

  const convertedLines = useMemo(
    () => workbook.columns.map((column) => new Set(column.converted_lines)),
    [workbook]
  );

  // Each field can only be used once, so selecting it here clears any other column
  const selectField = (index: number, field: string | null) => {
    setFields((current) =>
      current.map((value, idx) => {
        if (idx === index) {
          return field;
        }
        return field && value === field ? null : value;
      })
    );
  };

  const isIdentifier = (index: number): boolean =>
    workbook.fields.some(
      ({ key, identifier }) => identifier && key === fields[index]
    );

  // Some warnings depend on the selected fields, so update these as they change
  const warnings: { key: string; message: string }[] = [];

  if (!fields.includes('name') && !fields.includes('ipn')) {
    warnings.push({
      key: 'no_identifier',
      message: 'Select the column which holds the part name or IPN'
    });
  }

  for (const { code, message, column, lines } of workbook.warnings) {
    const selected = column === null ? null : fields[column];

    if (
      code === 'no_identifier' ||
      code === 'converted_value' ||
      (code === 'duplicate_column' && selected) ||
      (code === 'assumed_field' &&
        column !== null &&
        selected !== workbook.columns[column].field)
    ) {
      continue;
    }

    warnings.push({
      key: `${code}-${column}`,
      message: [message, describeLines(lines)].filter(Boolean).join('. ')
    });
  }

  for (const column of workbook.columns) {
    if (column.converted_lines.length > 0 && isIdentifier(column.index)) {
      warnings.push({
        key: `converted_value-${column.index}`,
        message: `'${columnName(column)}' has values stored as numbers or dates, so leading zeros may be missing. ${describeLines(column.converted_lines)}`
      });
    }
  }

  const mappedCount = fields.filter(Boolean).length;
  const pageCount = Math.ceil(workbook.rows.length / PAGE_SIZE);
  const rows = workbook.rows.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);

  return (
    <Stack gap='sm'>
      <Group justify='space-between'>
        <Stack gap={0}>
          <Text fw={600}>{workbook.filename}</Text>
          <Text size='sm' c='dimmed'>
            {workbook.sheet && `Sheet '${workbook.sheet}': `}
            {workbook.rows.length} rows, {mappedCount} of{' '}
            {workbook.columns.length} columns selected
          </Text>
        </Stack>
        <Button variant='default' onClick={onReset}>
          Choose another file
        </Button>
      </Group>

      <Alert color='blue' title='Preview only'>
        Check the field selected for each column. Nothing has been saved to
        InvenTree, and creating parts is not available yet.
      </Alert>

      {warnings.length > 0 && (
        <Alert color='yellow' title='Check these before continuing'>
          <List size='sm'>
            {warnings.map(({ key, message }) => (
              <List.Item key={key}>{message}</List.Item>
            ))}
          </List>
        </Alert>
      )}

      <Table.ScrollContainer minWidth={600}>
        <Table striped withTableBorder withColumnBorders>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Line</Table.Th>
              {workbook.columns.map((column) => (
                <Table.Th key={column.index} miw={170}>
                  <Stack gap={4}>
                    <Text size='sm' fw={600}>
                      {columnName(column)}
                    </Text>
                    <Select
                      size='xs'
                      aria-label={`Field for ${columnName(column)}`}
                      placeholder='Not imported'
                      data={options}
                      value={fields[column.index]}
                      onChange={(value) => selectField(column.index, value)}
                      clearable
                      searchable
                    />
                  </Stack>
                </Table.Th>
              ))}
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {rows.map((row) => (
              <Table.Tr key={row.line}>
                <Table.Td c='dimmed'>{row.line}</Table.Td>
                {row.values.map((value, idx) => {
                  const converted =
                    isIdentifier(idx) && convertedLines[idx].has(row.line);

                  return (
                    <Table.Td
                      key={idx}
                      c={fields[idx] ? undefined : 'dimmed'}
                      bg={
                        converted
                          ? 'var(--mantine-color-yellow-light)'
                          : undefined
                      }
                    >
                      {value}
                    </Table.Td>
                  );
                })}
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>

      {pageCount > 1 && (
        <Pagination total={pageCount} value={page} onChange={setPage} />
      )}
    </Stack>
  );
}
