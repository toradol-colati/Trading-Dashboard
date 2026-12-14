import { useEffect, useState } from 'react';

// Sotto i 768px (telefono) la UI passa alla versione a colonna singola.
// Sopra questa soglia il layout desktop resta identico a prima.
export const MOBILE_QUERY = '(max-width: 767px)';

export const isMobileViewport = () => window.matchMedia(MOBILE_QUERY).matches;

export function useIsMobile() {
  const [isMobile, setIsMobile] = useState(isMobileViewport);

  useEffect(() => {
    const media = window.matchMedia(MOBILE_QUERY);
    const onChange = () => setIsMobile(media.matches);
    media.addEventListener('change', onChange);
    return () => media.removeEventListener('change', onChange);
  }, []);

  return isMobile;
}
