export function CityCoverArt() {
  return (
    <div className="g-city-art" aria-hidden="true">
      <img src="/art/city-cover.webp" alt="" width="640" height="960" />
      <svg className="g-city-route-art" viewBox="0 0 480 110" fill="none" aria-hidden="true" focusable="false">
        <path d="M-8 100C52 106 72 44 134 38S229 106 301 86 389 26 487 37"
          stroke="#77746e" strokeWidth="2" strokeDasharray="3 7" strokeLinecap="round"/>
        <g transform="translate(45 27) rotate(-13 41 24) scale(1.12)">
          <path d="M2 2h85v15a8 8 0 0 0 0 16v15H2V33a8 8 0 0 0 0-16V2Z" fill="#e58b68"/>
          <path d="M22 18h28m-28 10h20m17-23v40" stroke="var(--city-cover-background)" strokeWidth="2" strokeLinecap="round"/>
        </g>
        <g transform="translate(202 28)">
          <path d="m49 48 22 22" stroke="#b7abd2" strokeWidth="12" strokeLinecap="round"/>
          <circle cx="31" cy="30" r="24" fill="var(--city-cover-background)" stroke="#b7abd2" strokeWidth="7"/>
          <path d="M21 30a10 10 0 0 1 10-10" stroke="#b7abd2" strokeWidth="2" strokeLinecap="round"/>
        </g>
        <g transform="translate(370 7)">
          <path d="M29 0C12 0 0 13 0 29c0 20 29 44 29 44s29-24 29-44C58 13 46 0 29 0Z" fill="#a6bcb1"/>
          <circle cx="29" cy="28" r="9" fill="var(--city-cover-background)"/>
        </g>
        <path d="M164 9v16m-8-8h16M325 32v18m-9-9h18M448 80v14m-7-7h14"
          stroke="#e4c994" strokeWidth="2" strokeLinecap="round"/>
      </svg>
    </div>
  );
}
