import {
  Alert,
  Button,
  Group,
  List,
  Paper,
  Select,
  Stack,
  Table,
  Text
} from '@mantine/core';
import {
  IconCircleCheck,
  IconExclamationCircle,
  IconFileSpreadsheet,
  IconInfoCircle
} from '@tabler/icons-react';
import { Fragment, useMemo } from 'react';

import type { Workbook, WorkbookColumn } from './types';
import { describeLines } from './utils';

// The number of rows to display from each end of the workbook
const PREVIEW_ROWS = 5;

function columnName(column: WorkbookColumn): string {
  return column.header || `Column ${column.index + 1}`;
}

/**
 * Display the contents of a workbook, and select how each column is imported.
 */
export function WorkbookPreview({
  workbook,
  fields,
  onFieldsChange,
  onReset,
  onContinue
}: {
  workbook: Workbook;
  // The selected field for each column
  fields: (string | null)[];
  onFieldsChange: (fields: (string | null)[]) => void;
  onReset: () => void;
  onContinue: () => void;
}) {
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
    onFieldsChange(
      fields.map((value, idx) => {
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

  const hasIdentifier = fields.includes('name') || fields.includes('ipn');

  if (!hasIdentifier) {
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
  const hiddenCount = Math.max(0, workbook.rows.length - 2 * PREVIEW_ROWS);
  const rows =
    hiddenCount > 0
      ? [
          ...workbook.rows.slice(0, PREVIEW_ROWS),
          ...workbook.rows.slice(-PREVIEW_ROWS)
        ]
      : workbook.rows;

  return (
    <Stack gap='sm'>
      <Paper p='sm'>
        <Group justify='space-between'>
          <Stack gap={0}>
            <Text fw={600}>{workbook.filename}</Text>
            <Text size='sm' c='dimmed'>
              {workbook.sheet && `Sheet '${workbook.sheet}': `}
              {workbook.rows.length} rows, {mappedCount} of{' '}
              {workbook.columns.length} columns selected
            </Text>
          </Stack>
          <Group gap='xs'>
            <Button
              variant='default'
              onClick={onReset}
              leftSection={<IconFileSpreadsheet />}
            >
              Choose another file
            </Button>
            <Button
              onClick={onContinue}
              color='green'
              leftSection={<IconCircleCheck />}
              disabled={!hasIdentifier || workbook.rows.length === 0}
            >
              Accept Columns
            </Button>
          </Group>
        </Group>
      </Paper>

      <Alert color='blue' title='Check the columns' icon={<IconInfoCircle />}>
        Select the field for each column, then review the changes. Nothing is
        saved to InvenTree until you start the import in the last step.
      </Alert>

      {warnings.length > 0 && (
        <Alert
          color='yellow'
          title='Check these before continuing'
          icon={<IconExclamationCircle />}
        >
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
            {rows.map((row, position) => (
              <Fragment key={row.line}>
                {hiddenCount > 0 && position === PREVIEW_ROWS && (
                  <Table.Tr>
                    <Table.Td colSpan={workbook.columns.length + 1} c='dimmed'>
                      {hiddenCount} more {hiddenCount === 1 ? 'row' : 'rows'}{' '}
                      not shown
                    </Table.Td>
                  </Table.Tr>
                )}
                <Table.Tr>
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
              </Fragment>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
    </Stack>
  );
}
