import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';

const ROOT_DIR = path.resolve(import.meta.dirname, '..', '..');
const SNAPSHOT_PATH = path.join(ROOT_DIR, 'metrics', 'metrics_snapshot.json');
const DIST_DIR = path.join(ROOT_DIR, 'timeline_frontend', 'dist');

test('frontend_build metrics match actual dist assets and gzip sizes', () => {
  const snapshot = JSON.parse(fs.readFileSync(SNAPSHOT_PATH, 'utf-8'));
  const feBuild = snapshot.frontend_build;

  assert.equal(feBuild.dist_exists, fs.existsSync(DIST_DIR));
  assert.ok(feBuild.total_raw_bytes > 0);
  assert.ok(feBuild.total_gzip_bytes > 0);
  assert.ok(feBuild.total_gzip_bytes < feBuild.total_raw_bytes);

  let rawSum = 0;
  let gzSum = 0;
  for (const [relPath, recorded] of Object.entries(feBuild.assets)) {
    const fullPath = path.join(DIST_DIR, relPath);
    assert.equal(fs.existsSync(fullPath), true, `Missing dist asset: ${relPath}`);
    const data = fs.readFileSync(fullPath);
    const gz = zlib.gzipSync(data, { level: 9 });
    assert.equal(recorded.raw_bytes, data.length, `Raw byte mismatch for ${relPath}`);
    // Python gzip.compress (level 9) and Node zlib.gzipSync (level 9) may differ slightly in OS/mtime header bytes
    assert.ok(Math.abs(recorded.gzip_bytes - gz.length) <= 64, `Gzip size drift for ${relPath}: ${recorded.gzip_bytes} vs ${gz.length}`);
    rawSum += data.length;
    gzSum += recorded.gzip_bytes;
  }

  assert.equal(feBuild.total_raw_bytes, rawSum);
  assert.equal(feBuild.total_gzip_bytes, gzSum);
});
