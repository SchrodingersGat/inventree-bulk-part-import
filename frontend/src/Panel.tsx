import {
  checkPluginVersion,
  type InvenTreePluginContext
} from '@inventreedb/ui';
import { Alert, Stack } from '@mantine/core';
import { useState } from 'react';

import type { Workbook } from './types';
import { WorkbookDropzone } from './WorkbookDropzone';
import { WorkbookPreview } from './WorkbookPreview';

const PARSE_URL = '/plugin/bulk-part-import/parse/';

// Large workbooks take longer to read than the default timeout allows
const PARSE_TIMEOUT = 90 * 1000;

/**
 * Extract a message from a failed request.
 */
function getErrorMessage(error: any): string {
  const data = error?.response?.data;
  const message = data?.file ?? data?.detail ?? data?.non_field_errors;

  if (message) {
    return Array.isArray(message) ? message.join(' ') : String(message);
  }

  if (error?.response?.status === 413) {
    return 'The file is larger than the server allows';
  }

  if (error?.code === 'ECONNABORTED') {
    return 'The server took too long to read the file';
  }

  return 'The file could not be read by the server';
}

/**
 * Import parts from a workbook.
 */
function BulkPartImportPanel({ context }: { context: InvenTreePluginContext }) {
  const [workbook, setWorkbook] = useState<Workbook | null>(null);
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
      setWorkbook(response.data);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  if (workbook) {
    return (
      <WorkbookPreview workbook={workbook} onReset={() => setWorkbook(null)} />
    );
  }

  return (
    <Stack gap='sm'>
      {error && (
        <Alert color='red' title='Could not read the workbook'>
          {error}
        </Alert>
      )}
      <WorkbookDropzone loading={loading} onFiles={loadFiles} />
    </Stack>
  );
}

// This is the function which is called by InvenTree to render the actual panel component
export function RenderBulkPartImportPanel(context: InvenTreePluginContext) {
  checkPluginVersion(context);

  return <BulkPartImportPanel context={context} />;
}
