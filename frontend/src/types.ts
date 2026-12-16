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
