import React from 'react';

interface AtlasSonarLogoProps {
  size?: number;
  className?: string;
}

export const AtlasSonarLogo: React.FC<AtlasSonarLogoProps> = ({ size = 36, className = '' }) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 40 40"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    className={className}
    aria-label="Atlas Sonar logo"
  >
    <defs>
      <linearGradient id="atlasSonarBg" x1="0" y1="0" x2="40" y2="40" gradientUnits="userSpaceOnUse">
        <stop offset="0%" stopColor="#0F172A" />
        <stop offset="55%" stopColor="#1E3A8A" />
        <stop offset="100%" stopColor="#0284C7" />
      </linearGradient>
      <linearGradient id="atlasSonarSweep" x1="20" y1="20" x2="34" y2="8" gradientUnits="userSpaceOnUse">
        <stop offset="0%" stopColor="#38BDF8" stopOpacity="0.55" />
        <stop offset="100%" stopColor="#38BDF8" stopOpacity="0.02" />
      </linearGradient>
    </defs>

    {/* Rounded emblem container */}
    <rect width="40" height="40" rx="10" fill="url(#atlasSonarBg)" />

    {/* Outer & inner sonar rings */}
    <circle cx="20" cy="20" r="13.5" stroke="#7DD3FC" strokeOpacity="0.28" strokeWidth="1.25" />
    <circle cx="20" cy="20" r="8.5" stroke="#7DD3FC" strokeOpacity="0.5" strokeWidth="1.25" />

    {/* Sonar sweep sector */}
    <path d="M20 20 L20 6.5 A13.5 13.5 0 0 1 32.2 14.2 Z" fill="url(#atlasSonarSweep)" />

    {/* Sweeping sonar beam */}
    <line x1="20" y1="20" x2="29.6" y2="10.4" stroke="#38BDF8" strokeWidth="1.6" strokeLinecap="round" />

    {/* Subtle Atlas peak / chevron beneath center */}
    <path
      d="M12.5 28.5 L20 17.5 L27.5 28.5"
      stroke="#E0F2FE"
      strokeOpacity="0.85"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
    />

    {/* Detected ping target dot */}
    <circle cx="27.2" cy="12.8" r="2" fill="#38BDF8" />

    {/* Focal sonar core */}
    <circle cx="20" cy="20" r="2.6" fill="#FFFFFF" />
  </svg>
);

export default AtlasSonarLogo;
