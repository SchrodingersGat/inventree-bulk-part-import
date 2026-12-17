import { useEffect } from 'react';

// Stop here if the wrong folder is dropped, as it could contain anything
export const MAX_FILES = 5000;

export interface DroppedFile {
  file: File;
  // Includes the folder, if one was dropped
  path: string;
}

/**
 * A file dropped outside a drop area would otherwise replace the InvenTree page.
 */
export function useIgnoreDrop() {
  useEffect(() => {
    const ignore = (event: Event) => event.preventDefault();

    window.addEventListener('dragover', ignore);
    window.addEventListener('drop', ignore);

    return () => {
      window.removeEventListener('dragover', ignore);
      window.removeEventListener('drop', ignore);
    };
  }, []);
}

/**
 * Read every file which was dropped, including those within folders.
 */
export async function readDroppedFiles(
  transfer: DataTransfer
): Promise<DroppedFile[]> {
  // These are only available until the first 'await'
  const entries = Array.from(transfer.items)
    .map((item) => item.webkitGetAsEntry())
    .filter((entry) => entry !== null);

  const found: DroppedFile[] = [];

  while (entries.length > 0 && found.length < MAX_FILES) {
    const entry = entries.shift() as FileSystemEntry;

    if (entry.isFile) {
      const file = await new Promise<File>((resolve, reject) =>
        (entry as FileSystemFileEntry).file(resolve, reject)
      );
      found.push({ file, path: entry.fullPath.replace(/^\//, '') });
    } else if (entry.isDirectory) {
      const reader = (entry as FileSystemDirectoryEntry).createReader();
      let children: FileSystemEntry[];

      // Each call returns a limited number of files, until none are left
      do {
        children = await new Promise<FileSystemEntry[]>((resolve, reject) =>
          reader.readEntries(resolve, reject)
        );
        entries.push(...children);
      } while (children.length > 0 && entries.length < MAX_FILES);
    }
  }

  return found;
}
