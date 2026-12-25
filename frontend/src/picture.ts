import type { PDFDocumentProxy } from 'pdfjs-dist';
import { ApiError } from './api';

// Also the largest picture that iPhones and iPads can draw.
const MAX_SIDE = 4096;
const THUMB_SIDE = 240;
const MAX_PAGES = 100;

/** A chosen file with its pages. Only PDF files can have more than one. */
export interface Pages {
  count: number;
  render: (page: number, thumbnail?: boolean) => Promise<Blob>;
}

/**
 * Turns SVG and PDF into a picture here in the browser. The server accepts nothing but pictures,
 * so scripts or links in such a file reach nobody.
 */
export async function openPicture(file: File): Promise<Pages> {
  const kind = file.name.toLowerCase().split('.').pop() ?? '';
  try {
    if (file.type === 'application/pdf' || kind === 'pdf') return await openPdf(file);
    if (file.type === 'image/svg+xml' || kind === 'svg') {
      const picture = await drawSvg(await file.text());
      return { count: 1, render: async () => picture };
    }
  } catch {
    throw new ApiError('image_invalid');
  }
  if (!['image/png', 'image/jpeg'].includes(file.type)) throw new ApiError('image_invalid');
  return { count: 1, render: async () => file };
}

function toBlob(canvas: HTMLCanvasElement): Promise<Blob> {
  return new Promise((resolve, reject) =>
    canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error('canvas'))), 'image/png'),
  );
}

function makeCanvas(width: number, height: number) {
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(width));
  canvas.height = Math.max(1, Math.round(height));
  const context = canvas.getContext('2d');
  if (!context) throw new Error('canvas');
  context.fillStyle = '#ffffff';
  context.fillRect(0, 0, canvas.width, canvas.height);
  return { canvas, context };
}

async function drawSvg(text: string): Promise<Blob> {
  const root = new DOMParser().parseFromString(text, 'image/svg+xml').documentElement;
  if (root.localName !== 'svg') throw new Error('svg');
  const box = (root.getAttribute('viewBox') ?? '').split(/[\s,]+/).map(Number);
  const width = box[2] || Number.parseFloat(root.getAttribute('width') ?? '');
  const height = box[3] || Number.parseFloat(root.getAttribute('height') ?? '');
  if (!(width > 0 && height > 0)) throw new Error('size');
  if (!root.hasAttribute('viewBox')) root.setAttribute('viewBox', `0 0 ${width} ${height}`);
  const scale = MAX_SIDE / Math.max(width, height);
  const { canvas, context } = makeCanvas(width * scale, height * scale);
  root.setAttribute('width', String(canvas.width));
  root.setAttribute('height', String(canvas.height));
  // As an image an SVG file runs no scripts and loads nothing from elsewhere.
  const source = new XMLSerializer().serializeToString(root);
  const url = URL.createObjectURL(new Blob([source], { type: 'image/svg+xml' }));
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    return await toBlob(canvas);
  } finally {
    URL.revokeObjectURL(url);
  }
}

async function openPdf(file: File): Promise<Pages> {
  const [pdfjs, worker] = await Promise.all([
    import('pdfjs-dist'),
    import('pdfjs-dist/build/pdf.worker.min.mjs?url'),
  ]);
  pdfjs.GlobalWorkerOptions.workerSrc = worker.default;
  const files = import.meta.env.DEV ? '/node_modules/pdfjs-dist' : '/pdfjs';
  const document_: PDFDocumentProxy = await pdfjs.getDocument({
    data: await file.arrayBuffer(),
    cMapUrl: `${files}/cmaps/`,
    standardFontDataUrl: `${files}/standard_fonts/`,
    wasmUrl: `${files}/wasm/`,
  }).promise;
  return {
    count: Math.min(document_.numPages, MAX_PAGES),
    render: async (number, thumbnail = false) => {
      const page = await document_.getPage(number);
      const natural = page.getViewport({ scale: 1 });
      const side = thumbnail ? THUMB_SIDE : MAX_SIDE;
      const viewport = page.getViewport({
        scale: side / Math.max(natural.width, natural.height),
      });
      const { canvas } = makeCanvas(viewport.width, viewport.height);
      await page.render({ canvas, viewport }).promise;
      return toBlob(canvas);
    },
  };
}
