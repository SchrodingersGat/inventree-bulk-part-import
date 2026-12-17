// Types for the response of the 'parse' endpoint

export interface ImportField {
  key: string;
  label: string;
  identifier: boolean;
}

export interface WorkbookColumn {
  index: number;
  header: string;
  field: string | null;
  converted_lines: number[];
}

export interface WorkbookRow {
  line: number;
  values: string[];
}

export interface WorkbookWarning {
  code: string;
  message: string;
  column: number | null;
  lines: number[];
}

export interface Workbook {
  filename: string;
  sheet: string;
  fields: ImportField[];
  columns: WorkbookColumn[];
  rows: WorkbookRow[];
  warnings: WorkbookWarning[];
}

// Types for the 'plan' endpoint

export type RowData = Record<string, string>;

export interface PlanRow {
  line: number;
  data: RowData;
}

export interface ExistingPart {
  pk: number;
  IPN: string;
  name: string;
  revision: string;
  description: string;
  active: boolean;
  // Whether an image can be added. An existing image is never replaced.
  image_status: 'none' | 'exists' | 'locked';
}

export interface PlanProblem {
  level: 'error' | 'decision' | 'warning';
  code: string;
  message: string;
  field: string | null;
}

export interface PlanChange {
  field: string;
  old: string | boolean;
  new: string | boolean;
}

export type PartAction = 'create' | 'update' | 'skip';

export interface PlannedPart {
  key: string;
  lines: number[];
  status: 'ready' | 'decision' | 'error' | 'skipped';
  action: PartAction | 'none' | null;
  data: {
    ipn: string;
    name: string;
    revision: string;
    description: string | null;
    category: string | null;
    // The name of the image file, if the workbook provides one
    image: string | null;
  };
  part: ExistingPart | null;
  candidates: ExistingPart[];
  choices: PartAction[];
  changes: PlanChange[];
  manufacturer_parts: {
    company: string;
    manufacturer: string;
    MPN: string;
    action: 'create' | 'none';
  }[];
  supplier_parts: {
    company: string;
    supplier: string;
    SKU: string;
    action: 'create' | 'link' | 'none';
  }[];
  problems: PlanProblem[];
  fingerprint: string;
}

export interface CompanyReference {
  pk: number;
  name: string;
}

export interface PlannedCompany {
  key: string;
  name: string;
  roles: string[];
  lines: number[];
  status: 'ready' | 'decision' | 'error' | 'skipped';
  action: 'use' | 'create' | 'skip' | null;
  company: CompanyReference | null;
  matches: CompanyReference[];
  new_roles: string[];
  can_create: boolean;
  can_select: boolean;
  message: string;
}

export interface ImportPlan {
  parts: PlannedPart[];
  companies: PlannedCompany[];
  summary: Record<
    'create' | 'update' | 'none' | 'decision' | 'error' | 'skipped',
    number
  >;
  // New parts cannot be imported without a category
  category_required: boolean;
  // The largest file which can be uploaded, in MB
  max_upload_size: number;
}

// An image which was added by the user. It is not uploaded until its part is imported.
export interface ImageFile {
  // The path of the file, if a folder was added
  id: string;
  file: File;
}

// The image for a single part
export interface PartImage {
  // Uploaded if the part is imported
  image: ImageFile | null;
  // The reason that an image is not used, if the user can correct this
  message: string | null;
  // The reason that an image cannot be added to this part
  blocked?: string;
}

export interface ImageUpload {
  // The existing part
  pk: number;
  part: PlannedPart;
  image: ImageFile;
  status: 'waiting' | 'saved' | 'exists' | 'locked' | 'failed';
  message: string;
}

export interface PartDecision {
  action: PartAction;
  part?: number;
}

export interface CompanyDecision {
  action: 'use' | 'create' | 'skip';
  company?: number;
  // Every role of a new company, as it is created along with the first part
  roles?: string[];
}

export interface CategoryReference {
  pk: number;
  pathstring: string;
}

// Everything which the user has changed while reviewing the import
export interface ReviewState {
  category: CategoryReference | null;
  manufacturers: boolean;
  suppliers: boolean;
  edits: Record<number, RowData>;
  removed: number[];
  // Lines which have been imported, so are no longer reviewed
  imported: number[];
  // The reason that each part could not be imported, if it was attempted
  failures: Record<string, string>;
  parts: Record<string, PartDecision>;
  companies: Record<string, CompanyDecision>;
  // The image selected for each part, or null to not use one
  images: Record<string, string | null>;
}

// The parts which are ready to import, once the review is complete
export interface ReviewedImport {
  plan: ImportPlan;
  parts: PlannedPart[];
  rows: PlanRow[];
  images: Map<string, PartImage>;
}

export interface ImportResult {
  part: PlannedPart;
  status:
    | 'created'
    | 'updated'
    | 'unchanged'
    | 'changed'
    | 'failed'
    | 'unknown';
  pk: number | null;
  message: string;
}

export interface ImportProgress {
  total: number;
  running: boolean;
  stopping: boolean;
  // Results for this attempt
  results: ImportResult[];
  // Set if the import ended early
  error: string | null;
}
