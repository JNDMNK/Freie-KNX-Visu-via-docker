import { type ChangeEvent, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ErrorText } from '../errors';
import { openPicture, type Pages } from '../picture';
import { useTask } from '../task';

interface Props {
  label: string;
  /** Gets the picture and the name of the file without its ending. */
  onPicture: (picture: Blob, name: string) => Promise<void>;
}

/** Choosing a file, and the page if it is a PDF with several. */
export function PictureUpload({ label, onPicture }: Props) {
  const { t } = useTranslation();
  const [pages, setPages] = useState<{ file: Pages; name: string } | null>(null);
  const { busy, error, run } = useTask();

  function choose(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = ''; // so the same file can be chosen again
    if (!file) return;
    const name = file.name.replace(/\.[^.]+$/, '');
    void run(async () => {
      setPages(null);
      const opened = await openPicture(file);
      if (opened.count === 1) await onPicture(await opened.render(1), name);
      else setPages({ file: opened, name });
    });
  }

  return (
    <>
      <label>
        {label}
        <input type="file" accept=".png,.jpg,.jpeg,.svg,.pdf" disabled={busy} onChange={choose} />
      </label>
      {busy && <p className="hint">{t('plans.reading')}</p>}
      <ErrorText error={error} />
      {pages && (
        <fieldset className="pages" disabled={busy}>
          <legend>{t('plans.choosePage')}</legend>
          {Array.from({ length: pages.file.count }, (_, index) => index + 1).map((page) => (
            <button
              key={page}
              type="button"
              className="quiet"
              onClick={() =>
                void run(async () => {
                  await onPicture(await pages.file.render(page), pages.name);
                  setPages(null);
                })
              }
            >
              <Thumbnail file={pages.file} page={page} />
              {t('plans.page', { page })}
            </button>
          ))}
        </fieldset>
      )}
    </>
  );
}

function Thumbnail({ file, page }: { file: Pages; page: number }) {
  const [url, setUrl] = useState<string>();
  useEffect(() => {
    let made: string | undefined;
    let gone = false;
    file.render(page, true).then(
      (picture) => {
        if (gone) return;
        made = URL.createObjectURL(picture);
        setUrl(made);
      },
      () => {}, // the page can still be chosen by its number
    );
    return () => {
      gone = true;
      if (made) URL.revokeObjectURL(made);
    };
  }, [file, page]);
  return <img src={url} alt="" />;
}
