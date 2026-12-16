import {
  Button,
  Divider,
  Group,
  Modal,
  SimpleGrid,
  Stack,
  Text,
  TextInput
} from '@mantine/core';
import { useState } from 'react';

import type { ImportField, PlanRow, RowData } from './types';

/**
 * Edit the values for a part. The workbook itself is not changed.
 */
export function EditRowsModal({
  rows,
  fields,
  onSave,
  onClose
}: {
  rows: PlanRow[];
  fields: ImportField[];
  onSave: (edits: Record<number, RowData>) => void;
  onClose: () => void;
}) {
  const [values, setValues] = useState<Record<number, RowData>>(() =>
    Object.fromEntries(rows.map(({ line, data }) => [line, { ...data }]))
  );

  return (
    <Modal opened onClose={onClose} title='Edit before importing' size='xl'>
      <Stack>
        {rows.length > 1 && (
          <Text size='sm' c='dimmed'>
            This part uses more than one line of the workbook. The part details
            must be the same on each line, or blank.
          </Text>
        )}
        {rows.map(({ line }) => (
          <Stack key={line} gap='xs'>
            <Divider label={`Line ${line}`} labelPosition='left' />
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              {fields.map(({ key, label }) => (
                <TextInput
                  key={key}
                  label={label}
                  aria-label={`${label}, line ${line}`}
                  value={values[line][key] ?? ''}
                  onChange={(event) => {
                    const value = event.currentTarget.value;
                    setValues((current) => ({
                      ...current,
                      [line]: { ...current[line], [key]: value }
                    }));
                  }}
                />
              ))}
            </SimpleGrid>
          </Stack>
        ))}
        <Group justify='flex-end'>
          <Button variant='default' onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={() => onSave(values)}>Save</Button>
        </Group>
      </Stack>
    </Modal>
  );
}
