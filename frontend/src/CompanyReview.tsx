import type { InvenTreePluginContext } from '@inventreedb/ui';
import {
  Badge,
  Button,
  Group,
  Loader,
  SegmentedControl,
  Stack,
  Table,
  Text
} from '@mantine/core';
import { IconBan, IconCircleCheck, IconCirclePlus } from '@tabler/icons-react';
import { useState } from 'react';

import type {
  CompanyDecision,
  CompanyReference,
  PlannedCompany
} from './types';
import { describeLines } from './utils';

const COMPANY_URL = '/plugin/bulk-part-import/company/';

type CompanyFilter = 'all' | 'pending' | 'closed';

export function isPending({ status }: PlannedCompany): boolean {
  return status === 'decision' || status === 'error';
}

const CHOICES = {
  use: {
    label: 'Existing company',
    color: 'green',
    icon: <IconCircleCheck size={14} />
  },
  create: {
    label: 'New company',
    color: 'blue',
    icon: <IconCirclePlus size={14} />
  },
  skip: { label: 'Left out', color: 'gray', icon: <IconBan size={14} /> }
};

/**
 * Display the choice which applies to a company.
 */
function CompanyChoice({
  company,
  decided
}: {
  company: PlannedCompany;
  // False if the company was matched without asking the user
  decided: boolean;
}) {
  const choice = company.action && CHOICES[company.action];

  if (!choice) {
    return <Text size='sm'>{company.message}</Text>;
  }

  return (
    <Group gap='xs'>
      <Badge
        color={choice.color}
        variant='filled'
        leftSection={choice.icon}
        miw='max-content'
      >
        {choice.label}
      </Badge>
      {company.action === 'use' && (
        <>
          <Text size='sm' fw={600}>
            {company.company?.name}
          </Text>
          {!decided && (
            <Text size='xs' c='dimmed'>
              Matched automatically
            </Text>
          )}
        </>
      )}
      {company.action === 'create' && (
        <Text size='sm'>
          <b>{company.name}</b> will be created
        </Text>
      )}
      {company.action === 'skip' && (
        <Text size='sm'>No data will be imported for this company</Text>
      )}
    </Group>
  );
}

/**
 * The choices for a single company.
 */
function CompanyActions({
  company,
  decided,
  disabled,
  onDecide,
  onSelect
}: {
  company: PlannedCompany;
  decided: boolean;
  disabled: boolean;
  onDecide: (decision: CompanyDecision | null) => void;
  onSelect: () => void;
}) {
  if (decided) {
    return (
      <Button
        size='xs'
        variant='default'
        disabled={disabled}
        onClick={() => onDecide(null)}
      >
        Undo
      </Button>
    );
  }

  // A choice already applies, so these only change it
  const settled = !isPending(company);
  const variant = settled ? 'subtle' : 'default';

  return (
    <>
      {company.matches.map(({ pk, name }) => (
        <Button
          key={pk}
          size='xs'
          variant='light'
          disabled={disabled}
          onClick={() => onDecide({ action: 'use', company: pk })}
        >
          Use &apos;{name}&apos; (#{pk})
        </Button>
      ))}
      {company.can_select && (
        <Button
          size='xs'
          variant={variant}
          disabled={disabled}
          onClick={onSelect}
        >
          {settled ? 'Use another company' : 'Select existing'}
        </Button>
      )}
      {company.status === 'decision' && company.can_create && (
        <Button
          size='xs'
          color='orange'
          disabled={disabled}
          onClick={() => onDecide({ action: 'create' })}
        >
          Create company
        </Button>
      )}
      <Button
        size='xs'
        variant={variant}
        disabled={disabled}
        onClick={() => onDecide({ action: 'skip' })}
      >
        Leave out
      </Button>
    </>
  );
}

/**
 * Review each company. New companies must be confirmed one at a time.
 */
export function CompanyReview({
  context,
  companies,
  decisions,
  isUpdating,
  onDecide
}: {
  context: InvenTreePluginContext;
  companies: PlannedCompany[];
  decisions: Record<string, CompanyDecision>;
  // True if the server has not yet applied the latest decision
  isUpdating: (key: string) => boolean;
  onDecide: (key: string, decision: CompanyDecision | null) => void;
}) {
  const [filter, setFilter] = useState<CompanyFilter>('all');
  const [selecting, setSelecting] = useState<PlannedCompany | null>(null);

  // The server provides the field definition, and checks the selected company
  const form = context.forms.create({
    url: COMPANY_URL,
    title: `Select existing company for '${selecting?.name ?? ''}'`,
    submitText: 'Select',
    successMessage: null,
    fields: {
      company: { filters: { active: true } }
    },
    onFormSuccess: (response: { company: CompanyReference }) => {
      if (selecting) {
        onDecide(selecting.key, {
          action: 'use',
          company: response.company.pk
        });
      }
    }
  });

  if (companies.length === 0) {
    return null;
  }

  const pending = companies.filter(isPending);
  const closed = companies.filter((company) => !isPending(company));
  const visible = { all: companies, pending, closed }[filter];

  return (
    // The title is provided by the section which contains this
    <>
      {form.modal}
      <Stack gap='xs'>
        {pending.length > 0 && (
          <Text size='sm'>
            Check the spelling of each name. A company which is created by
            mistake has to be removed by hand.
          </Text>
        )}
        <Group>
          <SegmentedControl
            size='xs'
            aria-label='Filter companies'
            value={filter}
            onChange={(value) => setFilter(value as CompanyFilter)}
            data={[
              { value: 'all', label: `All (${companies.length})` },
              { value: 'pending', label: `Pending (${pending.length})` },
              { value: 'closed', label: `Closed (${closed.length})` }
            ]}
          />
        </Group>
        {visible.length === 0 && (
          <Text size='sm' c='dimmed'>
            No companies to show
          </Text>
        )}
        <Table.ScrollContainer minWidth={600} maxHeight={450}>
          <Table>
            <Table.Tbody>
              {visible.map((company) => {
                const updating = isUpdating(company.key);
                // Keep the same display until the update is complete
                const decided = !!decisions[company.key] !== updating;

                return (
                  <Table.Tr
                    key={company.key}
                    aria-busy={updating}
                    opacity={updating ? 0.5 : undefined}
                    bg={
                      isPending(company)
                        ? 'var(--mantine-color-orange-light)'
                        : undefined
                    }
                  >
                    <Table.Td>
                      <Text size='sm' fw={600}>
                        {company.name}
                      </Text>
                      <Text size='xs' c='dimmed'>
                        {company.roles.join(', ')}.{' '}
                        {describeLines(company.lines)}
                      </Text>
                    </Table.Td>
                    <Table.Td>
                      {company.status === 'decision' ? (
                        <>
                          <Text
                            size='sm'
                            fs='italic'
                            fw={700}
                            c='light-dark(var(--mantine-color-red-9), var(--mantine-color-red-4))'
                          >
                            ⚠ No decision has been made for this company
                          </Text>
                          <Text size='sm' fs='italic'>
                            {company.message}
                          </Text>
                        </>
                      ) : company.status === 'error' ? (
                        <Text size='sm' c='red'>
                          {company.message}
                        </Text>
                      ) : (
                        <CompanyChoice company={company} decided={decided} />
                      )}
                      {company.action === 'use' &&
                        company.new_roles.map((role) => (
                          <Badge key={role} color='orange' variant='light'>
                            Will be marked as a {role}
                          </Badge>
                        ))}
                    </Table.Td>
                    <Table.Td>
                      <Group gap='xs' justify='flex-end'>
                        {updating && <Loader size='xs' />}
                        <CompanyActions
                          company={company}
                          decided={decided}
                          disabled={updating}
                          onDecide={(decision) =>
                            onDecide(company.key, decision)
                          }
                          onSelect={() => {
                            setSelecting(company);
                            form.open();
                          }}
                        />
                      </Group>
                    </Table.Td>
                  </Table.Tr>
                );
              })}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </Stack>
    </>
  );
}
