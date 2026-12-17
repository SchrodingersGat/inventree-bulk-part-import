import { Alert, Button, List, Stack, Text } from '@mantine/core';

import type { ImageUpload } from './types';

const MAX_LISTED = 10;

/**
 * List the images which were not uploaded, and allow the user to try again.
 */
export function FailedImages({
  uploads,
  busy,
  onRetry
}: {
  uploads: ImageUpload[];
  busy: boolean;
  onRetry: () => void;
}) {
  return (
    <Alert
      color='orange'
      title={busy ? 'Adding images' : `Images not added: ${uploads.length}`}
    >
      <Stack gap='xs' align='flex-start'>
        <Text size='sm'>
          These parts were imported, but their images were not saved.
        </Text>
        <List size='sm'>
          {uploads.slice(0, MAX_LISTED).map(({ part, image, message }) => (
            <List.Item key={part.key}>
              {part.data.ipn || part.data.name}, {image.id}: {message}
            </List.Item>
          ))}
          {uploads.length > MAX_LISTED && (
            <List.Item>{uploads.length - MAX_LISTED} more</List.Item>
          )}
        </List>
        <Button size='xs' variant='default' loading={busy} onClick={onRetry}>
          Try again
        </Button>
      </Stack>
    </Alert>
  );
}
