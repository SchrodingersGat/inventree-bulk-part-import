import { Progress, Stack, Text } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { IconCircleCheck, IconExclamationCircle } from '@tabler/icons-react';

import type { ImageUpload } from './types';

const ADDED_CLOSE_TIME = 3500;
const FAILED_CLOSE_TIME = 8000;

let count = 0;

function countImages(value: number): string {
  return `${value} ${value === 1 ? 'image' : 'images'}`;
}

/**
 * Display a single notification while a set of images is uploaded.
 *
 * Nothing is displayed until the first image is ready to upload.
 */
export function createUploadNotification(total: number) {
  // A finished notification may still be visible, so each one needs its own ID
  count += 1;
  const id = `bulk-part-import-images-${count}`;

  const done = new Map<string, ImageUpload['status']>();
  let expected = total;
  let visible = false;

  const render = () => {
    const props = {
      id,
      title: 'Uploading images',
      color: 'blue',
      loading: true,
      autoClose: false as const,
      message: (
        <Stack gap={4}>
          <Text size='sm'>
            {done.size} of {countImages(expected)}
          </Text>
          <Progress
            aria-label='Image upload progress'
            value={expected > 0 ? (done.size / expected) * 100 : 100}
            animated
          />
        </Stack>
      )
    };

    if (visible) {
      notifications.update(props);
    } else {
      visible = true;
      notifications.show(props);
    }
  };

  return {
    onUpload: ({ part, status }: ImageUpload) => {
      if (status !== 'waiting') {
        done.set(part.key, status);
      } else if (visible) {
        return;
      }

      render();
    },

    /**
     * Images are not uploaded for parts which could not be imported.
     */
    skip: (skipped: number) => {
      expected -= skipped;

      if (visible && skipped > 0) {
        render();
      }
    },

    finish: () => {
      if (!visible) {
        return;
      }

      const statuses = [...done.values()];
      const added = statuses.filter((status) => status === 'saved').length;
      const failed = statuses.filter((status) => status === 'failed').length;
      // The part already has an image, or is locked
      const unchanged = statuses.length - added - failed;

      notifications.update({
        id,
        title: failed > 0 ? 'Some images were not added' : 'Images uploaded',
        color: failed > 0 ? 'orange' : 'green',
        icon: failed > 0 ? <IconExclamationCircle /> : <IconCircleCheck />,
        loading: false,
        autoClose: failed > 0 ? FAILED_CLOSE_TIME : ADDED_CLOSE_TIME,
        message: [
          `${countImages(added)} added`,
          failed > 0 && `${failed} failed`,
          unchanged > 0 && `${unchanged} skipped`
        ]
          .filter(Boolean)
          .join(', ')
      });
    }
  };
}
