import { type ReactNode, useEffect, useId, useRef } from 'react';
import { useTranslation } from 'react-i18next';

interface Props {
  title: string;
  onClose: () => void;
  children: ReactNode;
  wide?: boolean;
}

/** A window on large screens, a sheet from below on phones. */
export function Dialog({ title, onClose, children, wide = false }: Props) {
  const { t } = useTranslation();
  const element = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    element.current?.showModal();
  }, []);
  return (
    // biome-ignore lint/a11y/useKeyWithClickEvents: Escape closes a dialog by itself
    <dialog
      ref={element}
      className={`sheet ${wide ? 'wide-sheet' : ''}`}
      aria-labelledby={titleId}
      onClose={onClose}
      onClick={(event) => event.target === element.current && element.current.close()}
    >
      <div className="sheet-body">
        <div className="sheet-title">
          <h2 id={titleId}>{title}</h2>
          <button type="button" className="quiet" onClick={() => element.current?.close()}>
            {t('common.close')}
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
