import { Image } from '@mantine/core';
import { useEffect, useState } from 'react';

import type { ImageFile } from './types';

/**
 * Display an image which has not been uploaded yet.
 */
export function ImageThumbnail({ image }: { image: ImageFile }) {
  const [url, setUrl] = useState<string | null>(null);

  useEffect(() => {
    const objectUrl = URL.createObjectURL(image.file);
    setUrl(objectUrl);

    return () => URL.revokeObjectURL(objectUrl);
  }, [image.file]);

  return (
    <Image
      src={url}
      alt={image.id}
      title={image.id}
      w={40}
      h={40}
      fit='contain'
      radius='xs'
      loading='lazy'
    />
  );
}
