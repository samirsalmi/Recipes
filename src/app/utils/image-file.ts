/** Shrinks a photo in the browser before it is uploaded: phone camera photos are often 5-20 MB,
 *  which is slow on mobile data. Draws the picture (upright, from its EXIF rotation) onto a
 *  canvas at most `maxEdge` px on its long side and re-encodes it as JPEG. When the browser
 *  can't decode the file (e.g. HEIC outside Safari) the original is returned unchanged and the
 *  server converts it instead (backend/app/import_photo.py). */
export async function shrinkImage(file: File, maxEdge = 2560, quality = 0.88): Promise<File> {
  if (typeof createImageBitmap !== 'function' || typeof document === 'undefined') return file;
  try {
    const bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' });
    const scale = Math.min(1, maxEdge / Math.max(bitmap.width, bitmap.height));
    if (scale === 1 && file.type === 'image/jpeg' && file.size <= SMALL_ENOUGH_BYTES) {
      bitmap.close();
      return file;
    }
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    const ctx = canvas.getContext('2d');
    if (!ctx) {
      bitmap.close();
      return file;
    }
    ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    bitmap.close();
    const blob = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/jpeg', quality));
    if (!blob) return file;
    const base = file.name.replace(/\.[^.]+$/, '') || 'photo';
    return new File([blob], `${base}.jpg`, { type: 'image/jpeg' });
  } catch {
    return file;
  }
}

const SMALL_ENOUGH_BYTES = 3 * 1024 * 1024;
