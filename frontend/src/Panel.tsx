import {
  checkPluginVersion,
  type InvenTreePluginContext
} from '@inventreedb/ui';
import { Alert, Divider, Stack, Stepper } from '@mantine/core';
import { type ReactNode, useState } from 'react';

import { PlanReview } from './PlanReview';
import type { ReviewState, Workbook } from './types';
import { getErrorMessage } from './utils';
import { WorkbookDropzone } from './WorkbookDropzone';
import { WorkbookPreview } from './WorkbookPreview';

const PARSE_URL = '/plugin/bulk-part-import/parse/';

// Large workbooks take longer to read than the default timeout allows
const PARSE_TIMEOUT = 90 * 1000;

const STEP_FILE = 0;
const STEP_COLUMNS = 1;
const STEP_REVIEW = 2;

/**
 * Start a new review. New parts are added to the category being viewed.
 */
function createReview(context: InvenTreePluginContext): ReviewState {
  const category = context.instance;
  const valid = category?.pk && category?.pathstring && !category?.structural;

  return {
    category: valid
      ? { pk: category.pk, pathstring: category.pathstring }
      : null,
    manufacturers: true,
    suppliers: true,
    edits: {},
    removed: [],
    parts: {},
    companies: {}
  };
}

/**
 * Import parts from a workbook.
 */
function BulkPartImportPanel({ context }: { context: InvenTreePluginContext }) {
  const [workbook, setWorkbook] = useState<Workbook | null>(null);
  const [fields, setFields] = useState<(string | null)[]>([]);
  const [reviewing, setReviewing] = useState<boolean>(false);
  const [review, setReview] = useState<ReviewState>(() =>
    createReview(context)
  );
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const loadFiles = async (files: File[]) => {
    if (files.length !== 1) {
      setError('Add one workbook at a time');
      return;
    }

    const data = new FormData();
    data.append('file', files[0]);

    setError(null);
    setLoading(true);

    try {
      const response = await context.api.post(PARSE_URL, data, {
        headers: { 'Content-Type': 'multipart/form-data' },
        timeout: PARSE_TIMEOUT
      });
      const loaded: Workbook = response.data;
      setFields(loaded.columns.map((column) => column.field));
      setReview(createReview(context));
      setReviewing(false);
      setWorkbook(loaded);
    } catch (err) {
      setError(
        getErrorMessage(err, 'The file could not be read by the server')
      );
    } finally {
      setLoading(false);
    }
  };

  let step = STEP_FILE;
  let content: ReactNode;

  if (workbook && reviewing) {
    step = STEP_REVIEW;
    content = (
      <PlanReview
        context={context}
        workbook={workbook}
        fields={fields}
        review={review}
        onReviewChange={setReview}
        onBack={() => setReviewing(false)}
      />
    );
  } else if (workbook) {
    step = STEP_COLUMNS;
    content = (
      <WorkbookPreview
        workbook={workbook}
        fields={fields}
        onFieldsChange={setFields}
        onReset={() => setWorkbook(null)}
        onContinue={() => setReviewing(true)}
      />
    );
  } else {
    content = (
      <>
        {error && (
          <Alert color='red' title='Could not read the workbook'>
            {error}
          </Alert>
        )}
        <WorkbookDropzone loading={loading} onFiles={loadFiles} />
      </>
    );
  }

  return (
    <Stack gap='md'>
      <Stepper
        active={step}
        size='xs'
        aria-label='Import progress'
        onStepClick={() => setReviewing(false)}
      >
        {/* Going back to the first step would discard the workbook */}
        <Stepper.Step
          label='Choose file'
          description='Add a workbook'
          allowStepSelect={false}
        />
        <Stepper.Step
          label='Select columns'
          description='Match columns to fields'
          allowStepSelect={step === STEP_REVIEW}
        />
        <Stepper.Step
          label='Review changes'
          description='Check each part'
          allowStepSelect={false}
        />
        <Stepper.Step
          label='Import'
          description='Not available yet'
          allowStepSelect={false}
        />
      </Stepper>
      <Divider />
      {content}
    </Stack>
  );
}

// This is the function which is called by InvenTree to render the actual panel component
export function RenderBulkPartImportPanel(context: InvenTreePluginContext) {
  checkPluginVersion(context);

  return <BulkPartImportPanel context={context} />;
}
