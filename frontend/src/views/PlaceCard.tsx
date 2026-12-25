import { type FormEvent, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type Place } from '../api';
import { ErrorText } from '../errors';
import { formatClock, setTimeZone } from '../i18n';
import { readPosition } from '../schedule';
import { useTask } from '../task';

interface Props {
  place: Place;
  reload: () => Promise<void>;
}

const written = (place: Pick<Place, 'latitude' | 'longitude'>) =>
  place.latitude === null ? '' : `${place.latitude}, ${place.longitude}`;

/** The time zone holds for every time in the app. */
export function PlaceCard({ place, reload }: Props) {
  const { t } = useTranslation();
  const [zone, setZone] = useState(place.timezone);
  const [position, setPosition] = useState(written(place));
  const [isDone, setDone] = useState(false);
  const { busy, error, run } = useTask();
  const zones = useMemo(() => {
    const known = Intl.supportedValuesOf('timeZone');
    return known.includes(place.timezone) ? known : [place.timezone, ...known];
  }, [place.timezone]);
  const found =
    position.trim() === '' ? { latitude: null, longitude: null } : readPosition(position);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!found) return;
    setDone(false);
    void run(async () => {
      const saved = await api.changePlace({ timezone: zone, ...found });
      setTimeZone(saved.timezone);
      setPosition(written(saved));
      await reload();
      setDone(true);
    });
  }

  function ask() {
    navigator.geolocation.getCurrentPosition(({ coords }) =>
      setPosition(`${coords.latitude.toFixed(4)}, ${coords.longitude.toFixed(4)}`),
    );
  }

  return (
    <section className="card" aria-labelledby="place-title">
      <h2 id="place-title">{t('place.title')}</h2>
      <form className="fields" onSubmit={submit}>
        <label>
          {t('place.timezone')}
          <select value={zone} onChange={(event) => setZone(event.target.value)}>
            {zones.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
          <span className="hint">{t('place.timezoneHint')}</span>
        </label>
        <label>
          {t('place.position')}
          <input
            value={position}
            maxLength={100}
            placeholder="52.5200, 13.4050"
            ref={(input) => input?.setCustomValidity(found ? '' : t('place.invalid'))}
            onChange={(event) => setPosition(event.target.value)}
          />
          <span className="hint">{t('place.positionHint')}</span>
        </label>
        {place.latitude !== null && (
          <p>
            {place.sunrise && place.sunset
              ? t('place.today', {
                  sunrise: formatClock(place.sunrise),
                  sunset: formatClock(place.sunset),
                })
              : t('place.noSun')}
          </p>
        )}
        <ErrorText error={error} />
        {isDone && <p role="status">{t('place.saved')}</p>}
        <div className="actions">
          <button type="submit" disabled={busy}>
            {t('common.save')}
          </button>
          {/* Browsers tell the position only over HTTPS. */}
          {window.isSecureContext && 'geolocation' in navigator && (
            <button type="button" className="quiet" onClick={ask}>
              {t('place.here')}
            </button>
          )}
        </div>
      </form>
    </section>
  );
}
