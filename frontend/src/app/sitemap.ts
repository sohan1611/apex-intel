import type { MetadataRoute } from 'next';
import { SITE_URL } from '@/lib/site';

export default function sitemap(): MetadataRoute.Sitemap {
  return ['/', '/about', '/pricing', '/sample-report', '/login', '/signup'].map((pathname) => ({
    url: new URL(pathname, SITE_URL).href,
  }));
}
