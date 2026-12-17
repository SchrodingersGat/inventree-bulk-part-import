import type { DroppedFile } from './dropFiles';
import type { ImageFile, PartImage, PlannedPart, PlanRow } from './types';

// The server accepts the same types
const IMAGE_EXTENSION = /\.(png|jpe?g|gif|webp|bmp)$/i;

// These are not allowed in file names, so are usually replaced
const RESERVED_CHARACTERS = /[\\/:*?"<>|]/g;

/**
 * Select the files which are images. A file replaces any other with the same path.
 */
export function addImageFiles(
  current: ImageFile[],
  files: DroppedFile[]
): { images: ImageFile[]; ignored: number } {
  const images = new Map(current.map((image) => [image.id, image]));
  let ignored = 0;

  for (const { file, path } of files) {
    // Files which start with a dot are created by the operating system
    if (IMAGE_EXTENSION.test(file.name) && !file.name.startsWith('.')) {
      images.set(path, { id: path, file });
    } else {
      ignored++;
    }
  }

  return { images: [...images.values()], ignored };
}

/**
 * Accents can be stored in two different ways, depending on the operating system.
 */
function normalize(text: string): string {
  return text.normalize('NFC').trim().toLowerCase();
}

class ImageIndex {
  private files = new Map<string, ImageFile[]>();
  private names = new Map<string, ImageFile[]>();

  constructor(images: ImageFile[]) {
    for (const image of images) {
      const file = normalize(image.file.name);
      const name = normalize(image.file.name.replace(IMAGE_EXTENSION, ''));
      this.files.set(file, [...(this.files.get(file) ?? []), image]);
      this.names.set(name, [...(this.names.get(name) ?? []), image]);
    }
  }

  /**
   * Find each image which is named after a part.
   */
  findText(text: string): ImageFile[] {
    const keys = new Set(
      [
        text,
        text.replace(RESERVED_CHARACTERS, '_'),
        text.replace(RESERVED_CHARACTERS, '-')
      ].map(normalize)
    );

    return text ? [...keys].flatMap((key) => this.names.get(key) ?? []) : [];
  }

  /**
   * Find an image by file name. Any folder is ignored.
   */
  findFile(path: string): ImageFile[] {
    const file = path.split(/[\\/]/).pop() ?? '';

    return (
      this.files.get(normalize(file)) ??
      this.names.get(normalize(file.replace(IMAGE_EXTENSION, ''))) ??
      []
    );
  }
}

/**
 * Work out which image is used for each part.
 *
 * Arguments:
 *   rows: Every row, including those already imported. If two parts could use the same
 *     image, this is still unclear after one of them has been imported.
 *   decisions: The image selected by the user for each part key (null for no image)
 *   maxSize: The largest file which the server accepts, in MB
 */
export function matchImages({
  images,
  parts,
  rows,
  decisions,
  maxSize
}: {
  images: ImageFile[];
  parts: PlannedPart[];
  rows: PlanRow[];
  decisions: Record<string, string | null>;
  maxSize: number;
}): { matches: Map<string, PartImage>; unused: ImageFile[] } {
  const index = new ImageIndex(images);
  const byId = new Map(images.map((image) => [image.id, image]));
  const used = new Set<string>();

  // Combine the rows for each part, in the same way as the server
  const identities = new Map<
    string,
    { ipn: string; name: string; image: string }
  >();

  for (const { line, data } of rows) {
    const { ipn = '', name = '', revision = '', image = '' } = data;
    const key = JSON.stringify(ipn || name ? [ipn, name, revision] : [line]);
    const identity = identities.get(key) ?? { ipn, name, image: '' };
    identity.image ||= image;
    identities.set(key, identity);
  }

  const findByPart = (ipn: string, name: string): ImageFile[] => {
    const found = index.findText(ipn);
    return found.length > 0 ? found : index.findText(name);
  };

  // The number of parts which each image is named after
  const claims = new Map<string, number>();

  for (const { ipn, name, image } of identities.values()) {
    if (image) {
      index.findFile(image).forEach(({ id }) => used.add(id));
      continue;
    }

    for (const { id } of findByPart(ipn, name)) {
      claims.set(id, (claims.get(id) ?? 0) + 1);
      used.add(id);
    }
  }

  const matchPart = (part: PlannedPart): PartImage => {
    const { ipn, name, image: filename } = part.data;
    const decision = decisions[part.key];

    if (decision === null) {
      return { image: null, message: null };
    }

    if (decision !== undefined && byId.has(decision)) {
      return { image: byId.get(decision) as ImageFile, message: null };
    }

    const found = filename ? index.findFile(filename) : findByPart(ipn, name);

    if (filename && found.length === 0) {
      return {
        image: null,
        message: `Image '${filename}' has not been added`
      };
    }

    if (found.length > 1) {
      return {
        image: null,
        message: `More than one image matches: ${found
          .slice(0, 5)
          .map(({ id }) => id)
          .join(', ')}`
      };
    }

    if (!filename && found.length === 1 && (claims.get(found[0].id) ?? 0) > 1) {
      return {
        image: null,
        message: `'${found[0].id}' also matches other parts`
      };
    }

    return { image: found[0] ?? null, message: null };
  };

  const matches = new Map<string, PartImage>();

  for (const part of parts) {
    if (part.status === 'skipped') {
      continue;
    }

    const match = matchPart(part);
    const status = part.part?.image_status ?? 'none';

    if (match.image) {
      used.add(match.image.id);
    }

    if (status !== 'none') {
      matches.set(part.key, {
        image: null,
        message: null,
        blocked:
          match.image || match.message
            ? status === 'exists'
              ? 'The part already has an image, which is kept'
              : 'The part is locked, so an image is not added'
            : undefined
      });
    } else if (match.image && match.image.file.size > maxSize * 1024 * 1024) {
      matches.set(part.key, {
        image: null,
        message: `'${match.image.id}' is larger than the limit of ${maxSize} MB`
      });
    } else {
      matches.set(part.key, match);
    }
  }

  return { matches, unused: images.filter(({ id }) => !used.has(id)) };
}
