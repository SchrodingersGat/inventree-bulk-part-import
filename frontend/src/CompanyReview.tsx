import { Alert, Badge, Button, Group, Stack, Table, Text } from '@mantine/core';

import type { CompanyDecision, PlannedCompany } from './types';
import { describeLines } from './utils';

function describeAction(company: PlannedCompany): string {
  switch (company.action) {
    case 'create':
      return 'A new company will be created';
    case 'skip':
      return 'Left out: no data will be imported for this company';
    case 'use':
      return `Uses '${company.company?.name}'`;
    default:
      return company.message;
  }
}

/**
 * Confirm each company which does not exist, one at a time.
 */
export function CompanyReview({
  companies,
  decisions,
  onDecide
}: {
  companies: PlannedCompany[];
  decisions: Record<string, CompanyDecision>;
  onDecide: (key: string, decision: CompanyDecision | null) => void;
}) {
  // Companies which already exist only need attention if they will be changed
  const visible = companies.filter(
    (company) =>
      company.status !== 'ready' ||
      company.new_roles.length > 0 ||
      decisions[company.key]
  );

  if (visible.length === 0) {
    return null;
  }

  const waiting = visible.filter(({ status }) => status === 'decision').length;

  return (
    <Alert
      color={waiting > 0 ? 'orange' : 'gray'}
      title={waiting > 0 ? `Companies to confirm: ${waiting}` : 'Companies'}
    >
      <Stack gap='xs'>
        {waiting > 0 && (
          <Text size='sm'>
            Check the spelling of each name. A company which is created by
            mistake has to be removed by hand.
          </Text>
        )}
        <Table.ScrollContainer minWidth={600}>
          <Table>
            <Table.Tbody>
              {visible.map((company) => (
                <Table.Tr key={company.key} data-company={company.name}>
                  <Table.Td>
                    <Text size='sm' fw={600}>
                      {company.name}
                    </Text>
                    <Text size='xs' c='dimmed'>
                      {company.roles.join(', ')}. {describeLines(company.lines)}
                    </Text>
                  </Table.Td>
                  <Table.Td>
                    <Text
                      size='sm'
                      c={company.status === 'error' ? 'red' : undefined}
                    >
                      {company.status === 'error'
                        ? company.message
                        : describeAction(company)}
                    </Text>
                    {company.action === 'use' &&
                      company.new_roles.map((role) => (
                        <Badge key={role} color='orange' variant='light'>
                          Will be marked as a {role}
                        </Badge>
                      ))}
                  </Table.Td>
                  <Table.Td>
                    <Group gap='xs' justify='flex-end'>
                      {decisions[company.key] ? (
                        <Button
                          size='xs'
                          variant='default'
                          onClick={() => onDecide(company.key, null)}
                        >
                          Undo
                        </Button>
                      ) : (
                        <>
                          {company.status === 'decision' &&
                            company.matches.map(({ pk, name }) => (
                              <Button
                                key={pk}
                                size='xs'
                                variant='light'
                                onClick={() =>
                                  onDecide(company.key, {
                                    action: 'use',
                                    company: pk
                                  })
                                }
                              >
                                Use &apos;{name}&apos; (#{pk})
                              </Button>
                            ))}
                          {company.status === 'decision' &&
                            company.can_create && (
                              <Button
                                size='xs'
                                color='orange'
                                onClick={() =>
                                  onDecide(company.key, { action: 'create' })
                                }
                              >
                                Create company
                              </Button>
                            )}
                          <Button
                            size='xs'
                            variant='default'
                            onClick={() =>
                              onDecide(company.key, { action: 'skip' })
                            }
                          >
                            Leave out
                          </Button>
                        </>
                      )}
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
