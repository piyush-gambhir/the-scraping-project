import { cp, mkdir, readdir, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';

const basePath = process.argv[2];

if (!basePath || !/^[a-z0-9-]+(\/[a-z0-9-]+)*$/.test(basePath)) {
  throw new Error(
    `Expected a URL-safe base path (e.g. "scraping-everything"), got: ${basePath ?? '<none>'}`,
  );
}

const source = path.resolve('out');
const destinationRoot = path.resolve('.cloudflare/assets');
const destination = path.join(destinationRoot, basePath);

await rm(destinationRoot, { recursive: true, force: true });
await mkdir(destination, { recursive: true });
await cp(source, destination, { recursive: true });

// Files in _next/static have a content hash or the build ID in their path, so browsers can keep them.
// List each one: a "_next/static/*" rule would also match missing files, and browsers would then
// keep the 404 page for a year. Cloudflare reads up to 100 rules and serves the rest with its default.
const entries = await readdir(path.join(destination, '_next/static'), {
  recursive: true,
  withFileTypes: true,
});
const rules = entries
  .filter((entry) => entry.isFile())
  .map((entry) => path.relative(destinationRoot, path.join(entry.parentPath, entry.name)))
  .sort()
  .map((file) => `/${file}\n  Cache-Control: public, max-age=31536000, immutable\n`);
await writeFile(path.join(destinationRoot, '_headers'), rules.join(''));

console.log(`[cloudflare] staged out/ -> .cloudflare/assets/${basePath}/`);
console.log(`[cloudflare] wrote _headers with ${rules.length} cache rules`);
