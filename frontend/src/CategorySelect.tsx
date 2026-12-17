import { type InvenTreePluginContext, ModelType } from '@inventreedb/ui';
import { Button, Group, Stack, Text } from '@mantine/core';
import { useState } from 'react';

import type { CategoryReference } from './types';
import { countParts, describeLines } from './utils';

export const CATEGORY_URL = '/plugin/bulk-part-import/category/';

/**
 * Select a category for specific rows of the workbook.
 */
export function useRowCategory(
  context: InvenTreePluginContext,
  onSelect: (lines: number[], category: string) => void
) {
  const [target, setTarget] = useState<{ title: string; lines: number[] }>({
    title: '',
    lines: []
  });

  const form = context.forms.create({
    url: CATEGORY_URL,
    title: target.title,
    submitText: 'Select',
    successMessage: null,
    fields: {
      category: {
        model: ModelType.partcategory,
        label: 'Category',
        description: describeLines(target.lines),
        required: true
      }
    },
    onFormSuccess: (response: { category: CategoryReference | null }) => {
      if (response.category) {
        onSelect(target.lines, response.category.pathstring);
      }
    }
  });

  return {
    modal: form.modal,
    open: (title: string, lines: number[]) => {
      setTarget({ title, lines });
      form.open();
    }
  };
}

/**
 * Select the category for new parts, using the category field from InvenTree.
 */
export function CategorySelect({
  context,
  value,
  missing,
  onChange
}: {
  context: InvenTreePluginContext;
  value: CategoryReference | null;
  // The number of new parts which cannot be imported without a category
  missing: number;
  onChange: (category: CategoryReference | null) => void;
}) {
  // The server provides the field definition, and checks the selected category
  const form = context.forms.create({
    url: CATEGORY_URL,
    title: 'Select category',
    submitText: 'Select',
    successMessage: null,
    fields: {
      category: { model: ModelType.partcategory, value: value?.pk ?? null }
    },
    onFormSuccess: (response: { category: CategoryReference | null }) =>
      onChange(response.category)
  });

  return (
    <Stack gap={4}>
      <Text size='sm' fw={600}>
        Category for new parts
      </Text>
      <Group gap='xs'>
        <Text
          size='sm'
          c={value ? undefined : 'dimmed'}
          style={{ minWidth: '100px' }}
        >
          {value?.pathstring ?? 'No category - select a default category'}
        </Text>
        <Button
          size='xs'
          variant='default'
          aria-label='Change category'
          onClick={() => form.open()}
        >
          Change
        </Button>
      </Group>
      {missing > 0 && (
        <Text size='sm' c='red'>
          {countParts(missing)} cannot be imported without a category. Select
          one here, or for each part below.
        </Text>
      )}
      {form.modal}
    </Stack>
  );
}
