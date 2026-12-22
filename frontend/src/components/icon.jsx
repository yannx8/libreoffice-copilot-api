const PATHS = {
  back: 'M15 5l-7 7 7 7',
  upload: 'M12 16V4m0 0L7 9m5-5l5 5M4 16v4h16v-4',
  download: 'M12 4v12m0 0l-5-5m5 5l5-5M4 20h16',
  check: 'M5 12.5l4.5 4.5L19 7.5',
  close: 'M6 6l12 12M18 6L6 18',
  file: 'M6 3h8l4 4v14H6zM14 3v4h4',
  restore: 'M4 5v5h5M4.6 10a8 8 0 1 1-.4 4',
  alert: 'M12 8v5m0 3.5v.01M12 3l9.5 17h-19z',
};

export default function Icon({name}) {
  return (
    <svg className="icon" viewBox="0 0 24 24" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  );
}
