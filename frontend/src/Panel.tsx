import {
  checkPluginVersion,
  type InvenTreePluginContext
} from '@inventreedb/ui';
import { Alert, Divider, Stack, Stepper } from '@mantine/core';
import { type ReactNode, useEffect, useRef, useState } from 'react';

import { FailedImages } from './FailedImages';
import { ImportPreview } from './ImportPreview';
import { ImportResults } from './ImportResults';
import { importParts, isImported, uploadImages } from './importParts';
import { PlanReview } from './PlanReview';
import type {
  ImageFile,
  ImageUpload,
  ImportProgress,
  ImportResult,
  PlannedPart,
  ReviewedImport,
  ReviewState,
  Workbook
} from './types';
import { createUploadNotification } from './uploadNotification';
import { getErrorMessage } from './utils';
import { WorkbookDropzone } from './WorkbookDropzone';
import { WorkbookPreview } from './WorkbookPreview';

const PARSE_URL = '/plugin/bulk-part-import/parse/';

// Large workbooks take longer to read than the default timeout allows
const PARSE_TIMEOUT = 90 * 1000;

const STEP_FILE = 0;
const STEP_COLUMNS = 1;
const STEP_REVIEW = 2;
const STEP_IMPORT = 3;
const STEP_COMPLETE = 4;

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
    imported: [],
    failures: {},
    parts: {},
    companies: {},
    images: {}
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
  // The parts to select from, before the import is started
  const [reviewed, setReviewed] = useState<ReviewedImport | null>(null);
  const [progress, setProgress] = useState<ImportProgress | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const [images, setImages] = useState<ImageFile[]>([]);
  // The image for each part which has been imported
  const [uploads, setUploads] = useState<Record<string, ImageUpload>>({});
  const [retrying, setRetrying] = useState<boolean>(false);

  const importing = progress?.running ?? false;
  const saving = importing || retrying;
  const failedUploads = Object.values(uploads).filter(
    ({ status }) => status === 'failed'
  );
  const stopRequested = useRef<boolean>(false);

  // If the user moves to another page, the import stops after the current batch
  useEffect(() => {
    stopRequested.current = false;

    return () => {
      stopRequested.current = true;
    };
  }, []);

  // Ask the user to confirm before the browser is closed during an import
  useEffect(() => {
    if (!saving) {
      return;
    }

    const confirmLeave = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener('beforeunload', confirmLeave);

    return () => window.removeEventListener('beforeunload', confirmLeave);
  }, [saving]);

  const onUpload = (upload: ImageUpload) =>
    setUploads((current) => ({ ...current, [upload.part.key]: upload }));

  const retryImages = async () => {
    setRetrying(true);
    stopRequested.current = false;
    const notification = createUploadNotification(failedUploads.length);

    await uploadImages({
      context,
      // The file may have been replaced since the last attempt
      uploads: failedUploads.map((upload) => ({
        ...upload,
        image: images.find(({ id }) => id === upload.image.id) ?? upload.image
      })),
      shouldStop: () => stopRequested.current,
      onUpload: (upload) => {
        onUpload(upload);
        notification.onUpload(upload);
      }
    });

    notification.finish();
    setRetrying(false);
  };

  const startImport = async (
    { plan, rows, images }: ReviewedImport,
    parts: PlannedPart[]
  ) => {
    // The review is repeated before anything else can be imported
    setReviewed(null);
    stopRequested.current = false;
    setProgress({
      total: parts.length,
      running: true,
      stopping: false,
      results: [],
      error: null
    });

    const hasImage = (part: PlannedPart) => !!images.get(part.key)?.image;
    const notification = createUploadNotification(
      parts.filter(hasImage).length
    );

    const onResults = (results: ImportResult[]) => {
      notification.skip(
        results.filter((result) => !isImported(result) && hasImage(result.part))
          .length
      );

      setProgress(
        (current) =>
          current && { ...current, results: [...current.results, ...results] }
      );

      // Finished parts are not reviewed or sent again
      setReview((current) => {
        const failures = { ...current.failures };

        for (const result of results) {
          delete failures[result.part.key];

          // The next review shows whether these were saved
          if (result.status === 'failed' || result.status === 'changed') {
            failures[result.part.key] = result.message;
          }
        }

        return {
          ...current,
          failures,
          imported: [
            ...current.imported,
            ...results.filter(isImported).flatMap(({ part }) => part.lines)
          ]
        };
      });
    };

    const error = await importParts({
      context,
      plan,
      parts,
      rows,
      review,
      images,
      shouldStop: () => stopRequested.current,
      onResults,
      onUpload: (upload) => {
        onUpload(upload);
        notification.onUpload(upload);
      }
    });

    notification.finish();

    setProgress((current) => current && { ...current, running: false, error });
  };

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
      setUploads({});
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

  if (workbook && progress) {
    step = importing ? STEP_IMPORT : STEP_COMPLETE;
    content = (
      <ImportResults
        progress={progress}
        uploads={uploads}
        busy={retrying}
        remaining={
          workbook.rows.length -
          new Set([...review.imported, ...review.removed]).size
        }
        onStop={() => {
          stopRequested.current = true;
          setProgress((current) => current && { ...current, stopping: true });
        }}
        onReview={() => setProgress(null)}
        onReset={() => {
          setProgress(null);
          setWorkbook(null);
          setImages([]);
        }}
      />
    );
  } else if (workbook && reviewed) {
    step = STEP_IMPORT;
    content = (
      <ImportPreview
        reviewed={reviewed}
        fields={workbook.fields}
        onBack={() => setReviewed(null)}
        onImport={(parts) => startImport(reviewed, parts)}
      />
    );
  } else if (workbook && reviewing) {
    step = STEP_REVIEW;
    content = (
      <PlanReview
        context={context}
        workbook={workbook}
        fields={fields}
        review={review}
        images={images}
        onImagesChange={setImages}
        onReviewChange={setReview}
        onBack={() => setReviewing(false)}
        onContinue={setReviewed}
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
        iconSize={20}
        onStepClick={(index) => {
          setReviewed(null);
          setReviewing(index === STEP_REVIEW);
        }}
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
          allowStepSelect={step === STEP_REVIEW || !!reviewed}
        />
        <Stepper.Step
          label='Review changes'
          description='Check each part'
          allowStepSelect={!!reviewed}
        />
        <Stepper.Step
          label='Import'
          description='Save the parts'
          allowStepSelect={false}
        />
      </Stepper>
      <Divider />
      {workbook && !importing && (retrying || failedUploads.length > 0) && (
        <FailedImages
          uploads={failedUploads}
          busy={retrying}
          onRetry={retryImages}
        />
      )}
      {content}
    </Stack>
  );
}

// This is the function which is called by InvenTree to render the actual panel component
export function RenderBulkPartImportPanel(context: InvenTreePluginContext) {
  checkPluginVersion(context);

  return <BulkPartImportPanel context={context} />;
}
