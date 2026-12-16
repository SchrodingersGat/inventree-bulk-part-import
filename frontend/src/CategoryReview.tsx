import { type InvenTreePluginContext, ModelType } from '@inventreedb/ui';
import {
  Alert,
  Button,
  Group,
  Loader,
  Stack,
  Table,
  Text
} from '@mantine/core';
import { useState } from 'react';

import { CATEGORY_URL } from './CategorySelect';
import type { CategoryReference, PlannedPart } from './types';
import { describeLines } from './utils';

interface InvalidCategory {
  name: string;
  message: string;
  lines: number[];
  updating: boolean;
}

/**
 * Correct each category which cannot be used, for every row at once.
 */
export function CategoryReview({
  context,
  parts,
  defaultCategory,
  isUpdating,
  onReplace
}: {
  context: InvenTreePluginContext;
  parts: PlannedPart[];
  defaultCategory: CategoryReference | null;
  isUpdating: (part: PlannedPart) => boolean;
  // An empty category means that the default is used
  onReplace: (lines: number[], category: string) => void;
}) {
  const [selecting, setSelecting] = useState<InvalidCategory | null>(null);

  const form = context.forms.create({
    url: CATEGORY_URL,
    title: `Select category to replace '${selecting?.name ?? ''}'`,
    submitText: 'Select',
    successMessage: null,
    fields: {
      category: {
        model: ModelType.partcategory,
        label: 'Category',
        description: 'Used for every row with this category',
        required: true
      }
    },
    onFormSuccess: (response: { category: CategoryReference | null }) => {
      if (selecting && response.category) {
        onReplace(selecting.lines, response.category.pathstring);
      }
    }
  });

  const categories = new Map<string, InvalidCategory>();

  for (const part of parts) {
    const problem = part.problems.find(
      ({ code }) => code === 'invalid_category'
    );

    if (!problem || part.status === 'skipped') {
      continue;
    }

    const name = part.data.category ?? '';
    const entry = categories.get(name) ?? {
      name,
      message: problem.message,
      lines: [],
      updating: false
    };

    entry.lines.push(...part.lines);
    entry.updating ||= isUpdating(part);
    categories.set(name, entry);
  }

  if (categories.size === 0) {
    return null;
  }

  return (
    <Alert color='red' title={`Categories to fix: ${categories.size}`}>
      {form.modal}
      <Stack gap='xs'>
        <Text size='sm'>
          Parts with these categories are not imported until this is fixed.
        </Text>
        <Table.ScrollContainer minWidth={600} maxHeight={300}>
          <Table>
            <Table.Tbody>
              {[...categories.values()].map((category) => (
                <Table.Tr
                  key={category.name}
                  aria-busy={category.updating}
                  opacity={category.updating ? 0.5 : undefined}
                >
                  <Table.Td>
                    <Text size='sm'>{category.message}</Text>
                    <Text size='xs' c='dimmed'>
                      {describeLines(category.lines)}
                    </Text>
                  </Table.Td>
                  <Table.Td>
                    <Group gap='xs' justify='flex-end'>
                      {category.updating && <Loader size='xs' />}
                      <Button
                        size='xs'
                        variant='default'
                        disabled={category.updating}
                        onClick={() => {
                          setSelecting(category);
                          form.open();
                        }}
                      >
                        Select category
                      </Button>
                      <Button
                        size='xs'
                        variant='default'
                        disabled={category.updating}
                        onClick={() => onReplace(category.lines, '')}
                      >
                        {defaultCategory
                          ? `Use '${defaultCategory.pathstring}'`
                          : 'Use no category'}
                      </Button>
                    </Group>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </Stack>
    </Alert>
  );
}
