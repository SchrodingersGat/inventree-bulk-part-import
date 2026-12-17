import { Button, FileButton, Group, Paper, Stack, Text } from '@mantine/core';
import { IconFileSpreadsheet } from '@tabler/icons-react';
import { type DragEvent, useState } from 'react';

import { useIgnoreDrop } from './dropFiles';

const FILE_TYPES = '.csv,.xls,.xlsx';

/**
 * An area which accepts a single workbook, by drag-and-drop or file selection.
 */
export function WorkbookDropzone({
  loading,
  onFiles
}: {
  loading: boolean;
  onFiles: (files: File[]) => void;
}) {
  const [dragging, setDragging] = useState<boolean>(false);

  useIgnoreDrop();

  const onDrop = (event: DragEvent) => {
    event.preventDefault();
    setDragging(false);

    const files = Array.from(event.dataTransfer.files);

    if (files.length > 0 && !loading) {
      onFiles(files);
    }
  };

  return (
    <Paper
      withBorder
      p='xl'
      aria-label='workbook-dropzone'
      style={{
        borderStyle: 'dashed',
        borderColor: dragging
          ? 'var(--mantine-primary-color-filled)'
          : undefined
      }}
      onDragOver={() => setDragging(true)}
      onDragLeave={() => setDragging(false)}
      onDrop={onDrop}
    >
      <Stack align='center' gap='xs'>
        <Text size='lg'>Drop data file here</Text>
        <Text size='sm' c='dimmed'>
          CSV, XLS or XLSX. The first row must contain the column names.
        </Text>
        <Group>
          <FileButton
            accept={FILE_TYPES}
            onChange={(file) => file && onFiles([file])}
          >
            {(props) => (
              <Button
                {...props}
                loading={loading}
                leftSection={<IconFileSpreadsheet />}
              >
                Select file
              </Button>
            )}
          </FileButton>
        </Group>
      </Stack>
    </Paper>
  );
}
