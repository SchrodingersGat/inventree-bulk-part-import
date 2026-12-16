import { type InvenTreePluginContext, ModelType } from '@inventreedb/ui';
import { Button, Group, Stack, Text } from '@mantine/core';

import type { CategoryReference } from './types';

export const CATEGORY_URL = '/plugin/bulk-part-import/category/';

/**
 * Select the category for new parts, using the category field from InvenTree.
 */
export function CategorySelect({
  context,
  value,
  onChange
}: {
  context: InvenTreePluginContext;
  value: CategoryReference | null;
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
        <Text size='sm' c={value ? undefined : 'dimmed'}>
          {value?.pathstring ?? 'No category'}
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
      {form.modal}
    </Stack>
  );
}
