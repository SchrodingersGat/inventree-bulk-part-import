import {
  Button,
  FileButton,
  Group,
  Paper,
  Select,
  Stack,
  Table,
  Text
} from '@mantine/core';
import { type DragEvent, useState } from 'react';

import {
  type DroppedFile,
  MAX_FILES,
  readDroppedFiles,
  useIgnoreDrop
} from './dropFiles';
import { ImageThumbnail } from './ImageThumbnail';
import { addImageFiles } from './matchImages';
import type { ImageFile, PartImage, PlannedPart } from './types';

const FILE_TYPES = '.png,.jpg,.jpeg,.gif,.webp,.bmp';

const MAX_LISTED = 50;

function countImages(count: number): string {
  return count === 1 ? '1 image' : `${count} images`;
}

/**
 * Add images to the import. They are kept in the browser until a part is imported.
 */
export function ImageReview({
  images,
  unused,
  parts,
  matches,
  onImagesChange,
  onAssign
}: {
  images: ImageFile[];
  // Images which do not match any part
  unused: ImageFile[];
  parts: PlannedPart[];
  matches: Map<string, PartImage>;
  onImagesChange: (images: ImageFile[]) => void;
  onAssign: (partKey: string, imageId: string) => void;
}) {
  const [dragging, setDragging] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(false);
  const [message, setMessage] = useState<string | null>(null);

  useIgnoreDrop();

  const addFiles = (files: DroppedFile[]) => {
    const { images: added, ignored } = addImageFiles(images, files);
    onImagesChange(added);
    setMessage(
      ignored > 0
        ? `${ignored} ${ignored === 1 ? 'file was' : 'files were'} ignored. Add PNG, JPEG, GIF, WebP or BMP images.`
        : null
    );
  };

  const selectFiles = (files: File[]) =>
    addFiles(
      files.map((file) => ({
        file,
        path: file.webkitRelativePath || file.name
      }))
    );

  const onDrop = async (event: DragEvent) => {
    event.preventDefault();
    setDragging(false);

    if (loading) {
      return;
    }

    setLoading(true);

    try {
      const files = await readDroppedFiles(event.dataTransfer);
      addFiles(files);

      if (files.length >= MAX_FILES) {
        setMessage(`Only the first ${MAX_FILES} files were read`);
      }
    } catch {
      setMessage('The files could not be read');
    } finally {
      setLoading(false);
    }
  };

  const partOptions =
    unused.length > 0
      ? parts
          .filter(
            ({ key, status, part }) =>
              status !== 'skipped' &&
              (part?.image_status ?? 'none') === 'none' &&
              !matches.get(key)?.image
          )
          .map(({ key, data }) => ({
            value: key,
            label:
              [data.ipn, data.name, data.revision && `Rev ${data.revision}`]
                .filter(Boolean)
                .join(' | ') || '(no name)'
          }))
      : [];

  return (
    <Paper
      withBorder
      p='sm'
      aria-label='image-dropzone'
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
      <Stack gap='xs'>
        <Group justify='space-between'>
          <Stack gap={0}>
            <Text size='sm' fw={600}>
              {images.length > 0
                ? `${countImages(images.length)} added`
                : 'Images (optional)'}
            </Text>
            <Text size='sm' c='dimmed'>
              Drop images or a folder here. Each image is matched to the image
              name in the workbook, or to the IPN or name of a part.
            </Text>
          </Stack>
          <Group gap='xs'>
            <FileButton multiple accept={FILE_TYPES} onChange={selectFiles}>
              {(props) => (
                <Button
                  {...props}
                  size='xs'
                  variant='default'
                  loading={loading}
                >
                  Select images
                </Button>
              )}
            </FileButton>
            <FileButton
              multiple
              inputProps={{ webkitdirectory: '' } as object}
              onChange={selectFiles}
            >
              {(props) => (
                <Button
                  {...props}
                  size='xs'
                  variant='default'
                  loading={loading}
                >
                  Select folder
                </Button>
              )}
            </FileButton>
            {images.length > 0 && (
              <Button
                size='xs'
                variant='subtle'
                color='red'
                onClick={() => {
                  onImagesChange([]);
                  setMessage(null);
                }}
              >
                Remove all
              </Button>
            )}
          </Group>
        </Group>

        {message && (
          <Text size='sm' c='orange'>
            {message}
          </Text>
        )}

        {unused.length > 0 && (
          <>
            <Text size='sm'>
              {countImages(unused.length)} not matched to a part. Select a part,
              or leave them out.
              {unused.length > MAX_LISTED &&
                ` The first ${MAX_LISTED} are listed.`}
            </Text>
            <Table.ScrollContainer minWidth={600} maxHeight={260}>
              <Table verticalSpacing={4} aria-label='Images without a part'>
                <Table.Tbody>
                  {unused.slice(0, MAX_LISTED).map((image) => (
                    <Table.Tr key={image.id}>
                      <Table.Td w={60}>
                        <ImageThumbnail image={image} />
                      </Table.Td>
                      <Table.Td style={{ overflowWrap: 'anywhere' }}>
                        {image.id}
                      </Table.Td>
                      <Table.Td w={320}>
                        <Select
                          size='xs'
                          aria-label={`Part for ${image.id}`}
                          placeholder='Select a part'
                          searchable
                          limit={MAX_LISTED}
                          nothingFoundMessage='No parts without an image'
                          data={partOptions}
                          value={null}
                          onChange={(key) => key && onAssign(key, image.id)}
                        />
                      </Table.Td>
                      <Table.Td w={90}>
                        <Button
                          size='xs'
                          variant='subtle'
                          color='red'
                          aria-label={`Remove ${image.id}`}
                          onClick={() =>
                            onImagesChange(
                              images.filter(({ id }) => id !== image.id)
                            )
                          }
                        >
                          Remove
                        </Button>
                      </Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
          </>
        )}
      </Stack>
    </Paper>
  );
}
