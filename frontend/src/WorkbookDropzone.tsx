import { Button, FileButton, Group, Paper, Stack, Text } from '@mantine/core';
import { type DragEvent, useEffect, useState } from 'react';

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

  // A file dropped outside this area would otherwise replace the InvenTree page
  useEffect(() => {
    const ignore = (event: Event) => event.preventDefault();

    window.addEventListener('dragover', ignore);
    window.addEventListener('drop', ignore);

    return () => {
      window.removeEventListener('dragover', ignore);
      window.removeEventListener('drop', ignore);
    };
  }, []);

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
        <Text size='lg'>Drop a parts workbook here</Text>
        <Text size='sm' c='dimmed'>
          CSV, XLS or XLSX. The first row must contain the column names.
        </Text>
        <Group>
          <FileButton
            accept={FILE_TYPES}
            onChange={(file) => file && onFiles([file])}
          >
            {(props) => (
              <Button {...props} loading={loading}>
                Select file
              </Button>
            )}
          </FileButton>
        </Group>
      </Stack>
    </Paper>
  );
}
