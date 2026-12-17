import type { InvenTreePluginContext } from '@inventreedb/ui';
import {
  Accordion,
  Alert,
  Badge,
  Button,
  Group,
  Loader,
  Pagination,
  Paper,
  SegmentedControl,
  Select,
  Stack,
  Switch,
  Table,
  Text,
  Title
} from '@mantine/core';
import { IconArrowLeft, IconCircleCheck } from '@tabler/icons-react';
import { type ReactNode, useEffect, useMemo, useState } from 'react';

import { CategoryReview } from './CategoryReview';
import { CategorySelect, useRowCategory } from './CategorySelect';
import { CompanyReview, isPending } from './CompanyReview';
import { useIgnoreDrop } from './dropFiles';
import { EditRowsModal } from './EditRowsModal';
import { ImageReview } from './ImageReview';
import { getPlanOptions } from './importParts';
import { matchImages } from './matchImages';
import { describePart, PartChanges } from './PartChanges';
import type {
  ImageFile,
  ImportPlan,
  PartDecision,
  PartImage,
  PlannedPart,
  PlanRow,
  ReviewedImport,
  ReviewState,
  Workbook
} from './types';
import { countParts, countRows, describeLines, getErrorMessage } from './utils';

const PLAN_URL = '/plugin/bulk-part-import/plan/';
const PLAN_TIMEOUT = 90 * 1000;
const PAGE_SIZE = 50;

type Category = keyof ImportPlan['summary'];

const CATEGORIES: Record<Category, { label: string; color: string }> = {
  decision: { label: 'Needs a decision', color: 'orange' },
  error: { label: 'Has errors', color: 'red' },
  create: { label: 'Create', color: 'green' },
  update: { label: 'Update', color: 'blue' },
  none: { label: 'No change', color: 'gray' },
  skipped: { label: 'Skipped', color: 'gray' }
};

const SECTIONS = ['settings', 'companies', 'images', 'parts'];

/**
 * A section which can be collapsed. Anything which needs attention is counted in the
 * header, as this is always visible.
 */
function ReviewSection({
  value,
  title,
  alerts,
  children
}: {
  value: string;
  title: string;
  alerts: { count: number; label: string; color: string }[];
  children: ReactNode;
}) {
  return (
    <Accordion.Item value={value}>
      <Accordion.Control style={{ cursor: 'pointer' }}>
        <Group gap='xs' justify='space-between'>
          <Title order={4}>{title}</Title>
          {alerts
            .filter(({ count }) => count > 0)
            .map(({ count, label, color }) => (
              <Badge
                key={label}
                color={color}
                variant='light'
                miw='max-content'
              >
                {count} {label}
              </Badge>
            ))}
        </Group>
      </Accordion.Control>
      <Accordion.Panel>
        <Stack gap='sm'>{children}</Stack>
      </Accordion.Panel>
    </Accordion.Item>
  );
}

function needsCategory(part: PlannedPart): boolean {
  return part.problems.some(({ code }) => code === 'category_required');
}

function getCategory(part: PlannedPart, match?: PartImage): Category {
  // The server does not know about the image
  if (part.status === 'ready' && part.action === 'none' && match?.image) {
    return 'update';
  }

  return part.status === 'ready' ? (part.action as Category) : part.status;
}

/**
 * Choose what to do with a part which may already exist.
 */
function PartDecisionSelect({
  part,
  decision,
  disabled,
  onDecide
}: {
  part: PlannedPart;
  disabled: boolean;
  decision?: PartDecision;
  onDecide: (decision: PartDecision | null) => void;
}) {
  const options = part.candidates.map((candidate) => ({
    value: String(candidate.pk),
    label: `Same as ${describePart(candidate)}`
  }));

  if (part.choices.includes('create')) {
    options.push({ value: 'create', label: 'Create a new part' });
  }

  // A decision is ignored by the server if it no longer applies
  const applied = part.action ? decision : undefined;

  return (
    <Select
      size='xs'
      aria-label={`Decision for ${part.data.name || part.data.ipn}`}
      placeholder='Select what to do'
      disabled={disabled}
      data={options}
      value={
        applied?.action === 'update'
          ? String(applied.part)
          : (applied?.action ?? null)
      }
      onChange={(value) => {
        if (!value) {
          onDecide(null);
        } else if (value === 'create') {
          onDecide({ action: 'create' });
        } else {
          onDecide({ action: 'update', part: Number(value) });
        }
      }}
      clearable
    />
  );
}

/**
 * Review what would be created and updated, before anything is saved.
 */
export function PlanReview({
  context,
  workbook,
  fields,
  review,
  images,
  onReviewChange,
  onImagesChange,
  onBack,
  onContinue
}: {
  context: InvenTreePluginContext;
  workbook: Workbook;
  fields: (string | null)[];
  review: ReviewState;
  images: ImageFile[];
  onImagesChange: (images: ImageFile[]) => void;
  onReviewChange: (update: (current: ReviewState) => ReviewState) => void;
  onBack: () => void;
  onContinue: (selection: ReviewedImport) => void;
}) {
  const [plan, setPlan] = useState<ImportPlan | null>(null);
  // The review which was used to create the current plan
  const [applied, setApplied] = useState<ReviewState>(review);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState<number>(0);
  const [filter, setFilter] = useState<string>('all');
  const [page, setPage] = useState<number>(1);
  const [editing, setEditing] = useState<PlanRow[] | null>(null);

  // This also applies while the images are collapsed
  useIgnoreDrop();

  const update = (changes: Partial<ReviewState>) =>
    onReviewChange((current) => ({ ...current, ...changes }));

  const labels = useMemo(
    () => Object.fromEntries(workbook.fields.map((f) => [f.key, f.label])),
    [workbook]
  );

  // Apply the selected columns, and any changes made by the user
  const allRows: PlanRow[] = useMemo(() => {
    const excluded = new Set(review.removed);

    return workbook.rows
      .filter(({ line }) => !excluded.has(line))
      .map(({ line, values }) => {
        const data: Record<string, string> = {};

        fields.forEach((field, index) => {
          if (field && values[index]) {
            data[field] = values[index];
          }
        });

        return { line, data: { ...data, ...review.edits[line] } };
      });
  }, [workbook, fields, review.removed, review.edits]);

  const rows: PlanRow[] = useMemo(() => {
    const imported = new Set(review.imported);
    return allRows.filter(({ line }) => !imported.has(line));
  }, [allRows, review.imported]);

  const { matches, unused } = useMemo(
    () =>
      matchImages({
        images,
        parts: plan?.parts ?? [],
        rows: allRows,
        decisions: review.images,
        maxSize: plan?.max_upload_size ?? 0
      }),
    [images, plan, allRows, review.images]
  );

  useEffect(() => {
    if (rows.length === 0) {
      setPlan(null);
      setLoading(false);
      return;
    }

    const controller = new AbortController();

    setLoading(true);
    setError(null);

    context.api
      .post(
        PLAN_URL,
        {
          ...getPlanOptions(review),
          rows,
          part_decisions: Object.entries(review.parts).map(
            ([key, decision]) => ({ key, ...decision })
          ),
          company_decisions: Object.entries(review.companies).map(
            ([key, decision]) => ({ key, ...decision })
          )
        },
        { timeout: PLAN_TIMEOUT, signal: controller.signal }
      )
      .then((response) => {
        setPlan(response.data);
        setApplied(review);
        setLoading(false);
      })
      .catch((err) => {
        // A newer request has replaced this one
        if (controller.signal.aborted) {
          return;
        }

        // Do not leave an outdated plan on the screen
        setPlan(null);
        setError(getErrorMessage(err, 'The server could not check the rows'));
        setLoading(false);
      });

    return () => controller.abort();
  }, [
    context.api,
    attempt,
    rows,
    review.category,
    review.manufacturers,
    review.suppliers,
    review.parts,
    review.companies
  ]);

  const setCategory = (lines: number[], category: string) =>
    onReviewChange((current) => ({
      ...current,
      edits: {
        ...current.edits,
        ...Object.fromEntries(
          lines.map((line) => [line, { ...current.edits[line], category }])
        )
      }
    }));

  const rowCategory = useRowCategory(context, setCategory);

  const decidePart = (key: string, decision: PartDecision | null) =>
    onReviewChange((current) => {
      const { [key]: _removed, ...parts } = current.parts;
      const { [key]: _failure, ...failures } = current.failures;
      return {
        ...current,
        failures,
        parts: decision ? { ...parts, [key]: decision } : parts
      };
    });

  // A row is inactive until the server has applied the latest change to it
  const isPartUpdating = ({ key, lines }: PlannedPart): boolean =>
    review.parts[key] !== applied.parts[key] ||
    lines.some(
      (line) =>
        review.edits[line] !== applied.edits[line] ||
        review.removed.includes(line) !== applied.removed.includes(line)
    );

  const missingCategory = (plan?.parts ?? []).filter(
    (part) => part.status !== 'skipped' && needsCategory(part)
  ).length;

  const selectImage = (key: string, image: string | null) =>
    onReviewChange((current) => ({
      ...current,
      images: { ...current.images, [key]: image }
    }));

  const imageOptions = useMemo(() => images.map(({ id }) => id), [images]);

  const groups: Record<Category, PlannedPart[]> = {
    create: [],
    update: [],
    none: [],
    decision: [],
    error: [],
    skipped: []
  };

  for (const part of plan?.parts ?? []) {
    groups[getCategory(part, matches.get(part.key))].push(part);
  }

  const imageProblems = (plan?.parts ?? []).filter(
    ({ key }) => matches.get(key)?.message
  );

  const invalidCategory = (plan?.parts ?? []).filter(
    ({ status, problems }) =>
      status !== 'skipped' &&
      problems.some(({ code }) => code === 'invalid_category')
  ).length;

  const pendingCompanies = (plan?.companies ?? []).filter(isPending).length;

  // Parts with errors or open questions are left in the review
  const importable = (plan?.parts ?? []).filter((part) =>
    ['create', 'update'].includes(getCategory(part, matches.get(part.key)))
  );
  const importTotal =
    importable.length + groups.decision.length + groups.error.length;

  // This option is removed once every image has been corrected
  const currentFilter =
    filter === 'images' && imageProblems.length === 0 ? 'all' : filter;

  const visible =
    currentFilter === 'all'
      ? (plan?.parts ?? [])
      : currentFilter === 'images'
        ? imageProblems
        : groups[currentFilter as Category];
  const pageCount = Math.max(1, Math.ceil(visible.length / PAGE_SIZE));
  const currentPage = Math.min(page, pageCount);

  return (
    <Stack gap='sm'>
      {rowCategory.modal}
      <Paper p='md'>
        <Group justify='space-between'>
          <Stack gap={0}>
            <Group gap='xs'>
              <Text fw={600}>Review changes</Text>
              {loading && <Loader size='xs' aria-label='Checking rows' />}
            </Group>
            <Text size='sm' c='dimmed'>
              {workbook.filename}: {countRows(rows.length)}
            </Text>
          </Stack>
          <Group gap='xs'>
            <Button
              variant='default'
              onClick={onBack}
              leftSection={<IconArrowLeft />}
            >
              Back to columns
            </Button>
            <Button
              // Only continue with what is currently shown to the user
              disabled={loading || !plan || importable.length === 0}
              color='green'
              leftSection={<IconCircleCheck />}
              onClick={() =>
                plan &&
                onContinue({ plan, parts: importable, rows, images: matches })
              }
            >
              {importable.length === importTotal
                ? `Continue with ${countParts(importTotal)}`
                : `Continue with ${importable.length} of ${importTotal} parts`}
            </Button>
          </Group>
        </Group>
      </Paper>

      <Alert color='blue' title='Check before importing'>
        These rows have not been saved to InvenTree. Parts which have errors or
        need a decision are not imported, and stay here until they are resolved.
        Your changes here are lost if you leave this page.
      </Alert>

      {error && (
        <Alert color='red' title='Could not check the rows'>
          <Stack gap='xs' align='flex-start'>
            {error}
            <Button
              size='xs'
              variant='default'
              onClick={() => setAttempt((current) => current + 1)}
            >
              Try again
            </Button>
          </Stack>
        </Alert>
      )}

      <Accordion multiple variant='separated' defaultValue={SECTIONS}>
        <ReviewSection
          value='settings'
          title='Settings'
          alerts={[
            {
              count: missingCategory + invalidCategory,
              label: 'without a valid category',
              color: 'red'
            }
          ]}
        >
          <Group align='flex-end' gap='xl'>
            <Stack gap='xs'>
              <CategorySelect
                context={context}
                value={review.category}
                missing={missingCategory}
                onChange={(category) => update({ category })}
              />
              <Switch
                label='Manufacturer data'
                description='Create manufacturer data for imported parts'
                checked={review.manufacturers}
                onChange={(event) =>
                  update({ manufacturers: event.currentTarget.checked })
                }
              />
              <Switch
                label='Supplier data'
                description='Create supplier data for imported parts'
                checked={review.suppliers}
                onChange={(event) =>
                  update({ suppliers: event.currentTarget.checked })
                }
              />
            </Stack>
          </Group>

          {plan && (
            <CategoryReview
              parts={plan.parts}
              defaultCategory={review.category}
              isUpdating={isPartUpdating}
              required={plan.category_required}
              onSelect={rowCategory.open}
              onReplace={setCategory}
            />
          )}
        </ReviewSection>

        {plan && plan.companies.length > 0 && (
          <ReviewSection
            value='companies'
            title={`Companies (${plan.companies.length})`}
            alerts={[
              { count: pendingCompanies, label: 'to confirm', color: 'orange' }
            ]}
          >
            <CompanyReview
              context={context}
              companies={plan.companies}
              decisions={review.companies}
              isUpdating={(key) =>
                review.companies[key] !== applied.companies[key]
              }
              onDecide={(key, decision) =>
                onReviewChange((current) => {
                  const { [key]: _removed, ...companies } = current.companies;
                  return {
                    ...current,
                    companies: decision
                      ? { ...companies, [key]: decision }
                      : companies
                  };
                })
              }
            />
          </ReviewSection>
        )}

        {plan && (
          <ReviewSection
            value='images'
            title={`Images (${images.length})`}
            alerts={[
              {
                count: imageProblems.length,
                label:
                  imageProblems.length === 1
                    ? 'part to check'
                    : 'parts to check',
                color: 'yellow'
              },
              { count: unused.length, label: 'not matched', color: 'gray' }
            ]}
          >
            <ImageReview
              images={images}
              unused={unused}
              parts={plan.parts}
              matches={matches}
              onImagesChange={onImagesChange}
              onAssign={selectImage}
            />
          </ReviewSection>
        )}

        <ReviewSection
          value='parts'
          title={`Parts (${plan?.parts.length ?? 0})`}
          alerts={[
            {
              count: groups.error.length,
              label: groups.error.length === 1 ? 'has errors' : 'have errors',
              color: CATEGORIES.error.color
            },
            {
              count: groups.decision.length,
              label: 'to decide',
              color: CATEGORIES.decision.color
            }
          ]}
        >
          {review.removed.length > 0 && (
            <Group gap='xs'>
              <Text size='sm' c='dimmed'>
                {countRows(review.removed.length)} removed
              </Text>
              <Button
                size='compact-xs'
                variant='subtle'
                onClick={() => update({ removed: [] })}
              >
                Restore
              </Button>
            </Group>
          )}

          {!loading && rows.length === 0 && (
            <Text size='sm' c='dimmed'>
              There are no rows left to import.
            </Text>
          )}

          {plan && (
            <>
              <SegmentedControl
                aria-label='Filter parts'
                value={currentFilter}
                onChange={(value) => {
                  setFilter(value);
                  setPage(1);
                }}
                data={[
                  { value: 'all', label: `All (${plan.parts.length})` },
                  ...Object.entries(CATEGORIES).map(([value, { label }]) => ({
                    value,
                    label: `${label} (${groups[value as Category].length})`
                  })),
                  ...(imageProblems.length > 0
                    ? [
                        {
                          value: 'images',
                          label: `Images to check (${imageProblems.length})`
                        }
                      ]
                    : [])
                ]}
              />

              <Table.ScrollContainer minWidth={1000}>
                <Table striped withTableBorder verticalSpacing='xs'>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Line</Table.Th>
                      <Table.Th>Status</Table.Th>
                      <Table.Th>Part</Table.Th>
                      <Table.Th>What will happen</Table.Th>
                      <Table.Th />
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {visible
                      .slice(
                        (currentPage - 1) * PAGE_SIZE,
                        currentPage * PAGE_SIZE
                      )
                      .map((part) => {
                        const { label, color } =
                          CATEGORIES[getCategory(part, matches.get(part.key))];
                        const { ipn, name, revision } = part.data;
                        const updating = isPartUpdating(part);

                        return (
                          <Table.Tr
                            key={part.key}
                            aria-busy={updating}
                            opacity={updating ? 0.5 : undefined}
                          >
                            <Table.Td
                              c='dimmed'
                              title={describeLines(part.lines)}
                            >
                              {part.lines.slice(0, 3).join(', ')}
                              {part.lines.length > 3 && '...'}
                            </Table.Td>
                            <Table.Td>
                              <Badge
                                color={color}
                                variant='light'
                                miw='max-content'
                              >
                                {label}
                              </Badge>
                            </Table.Td>
                            <Table.Td
                              maw={300}
                              style={{ wordBreak: 'break-word' }}
                            >
                              <Text size='sm' fw={600}>
                                {ipn || name || '(no name)'}
                              </Text>
                              <Text size='xs' c='dimmed'>
                                {[
                                  ipn && name,
                                  revision && `Revision ${revision}`
                                ]
                                  .filter(Boolean)
                                  .join(', ')}
                              </Text>
                            </Table.Td>
                            <Table.Td
                              miw={480}
                              style={{ overflowWrap: 'anywhere' }}
                            >
                              <Stack gap={4}>
                                {review.failures[part.key] && (
                                  <Text size='sm' c='red' fw={600}>
                                    Not imported: {review.failures[part.key]}
                                  </Text>
                                )}
                                <PartChanges
                                  part={part}
                                  labels={labels}
                                  match={matches.get(part.key)}
                                  selectImage={
                                    images.length > 0 &&
                                    part.status !== 'skipped' &&
                                    (part.part?.image_status ?? 'none') ===
                                      'none' && (
                                      <Select
                                        size='xs'
                                        aria-label={`Image for ${name || ipn}`}
                                        placeholder='No image'
                                        searchable
                                        clearable
                                        limit={50}
                                        nothingFoundMessage='No images found'
                                        disabled={updating}
                                        data={imageOptions}
                                        value={
                                          matches.get(part.key)?.image?.id ??
                                          null
                                        }
                                        onChange={(image) =>
                                          selectImage(part.key, image)
                                        }
                                      />
                                    )
                                  }
                                />
                                {part.status !== 'skipped' &&
                                  needsCategory(part) && (
                                    <Button
                                      size='xs'
                                      variant='default'
                                      disabled={updating}
                                      style={{ alignSelf: 'flex-start' }}
                                      onClick={() =>
                                        rowCategory.open(
                                          `Select category for '${name || ipn}'`,
                                          part.lines
                                        )
                                      }
                                    >
                                      Select category
                                    </Button>
                                  )}
                                {part.status !== 'skipped' &&
                                  part.choices.includes('update') && (
                                    <PartDecisionSelect
                                      part={part}
                                      disabled={updating}
                                      decision={review.parts[part.key]}
                                      onDecide={(decision) =>
                                        decidePart(part.key, decision)
                                      }
                                    />
                                  )}
                              </Stack>
                            </Table.Td>
                            <Table.Td>
                              <Group gap='xs' justify='flex-end' wrap='nowrap'>
                                {part.status === 'skipped' ? (
                                  <Button
                                    size='xs'
                                    variant='default'
                                    disabled={updating}
                                    onClick={() => decidePart(part.key, null)}
                                  >
                                    Include
                                  </Button>
                                ) : (
                                  <>
                                    <Button
                                      size='xs'
                                      variant='default'
                                      disabled={updating}
                                      onClick={() =>
                                        setEditing(
                                          rows.filter(({ line }) =>
                                            part.lines.includes(line)
                                          )
                                        )
                                      }
                                    >
                                      Edit
                                    </Button>
                                    <Button
                                      size='xs'
                                      variant='default'
                                      disabled={updating}
                                      onClick={() =>
                                        decidePart(part.key, { action: 'skip' })
                                      }
                                    >
                                      Skip
                                    </Button>
                                  </>
                                )}
                                <Button
                                  size='xs'
                                  variant='subtle'
                                  color='red'
                                  disabled={updating}
                                  onClick={() =>
                                    onReviewChange((current) => ({
                                      ...current,
                                      removed: [
                                        ...current.removed,
                                        ...part.lines
                                      ]
                                    }))
                                  }
                                >
                                  Remove
                                </Button>
                              </Group>
                            </Table.Td>
                          </Table.Tr>
                        );
                      })}
                  </Table.Tbody>
                </Table>
              </Table.ScrollContainer>

              {visible.length === 0 && (
                <Text size='sm' c='dimmed'>
                  No parts to show
                </Text>
              )}

              {pageCount > 1 && (
                <Pagination
                  total={pageCount}
                  value={currentPage}
                  onChange={setPage}
                />
              )}
            </>
          )}
        </ReviewSection>
      </Accordion>

      {editing && (
        <EditRowsModal
          rows={editing}
          fields={workbook.fields}
          onClose={() => setEditing(null)}
          onSave={(edits) => {
            onReviewChange((current) => ({
              ...current,
              edits: { ...current.edits, ...edits }
            }));
            setEditing(null);
          }}
        />
      )}
    </Stack>
  );
}
