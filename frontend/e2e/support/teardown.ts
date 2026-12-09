import { spawnSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

/**
 * Runs once after the whole suite: drops the databases the three e2e backends created
 * (`<prefix>_e2e_users`, `..._travel` and `..._planner` for the main, gated and review
 * stacks) so nothing lingers in MongoDB afterwards. It calls `scripts/e2e_cleanup.py`, which
 * matches exactly `*_e2e_users|travel|planner` and nothing else, with the repository's own
 * virtualenv. A cleanup problem is reported but never fails the test run.
 */
export default async function globalTeardown(): Promise<void> {
  const root = fileURLToPath(new URL('../../../', import.meta.url));
  const python =
    process.platform === 'win32'
      ? path.join(root, '.venv', 'Scripts', 'python.exe')
      : path.join(root, '.venv', 'bin', 'python');
  const result = spawnSync(python, ['-m', 'scripts.e2e_cleanup'], {
    cwd: root,
    encoding: 'utf-8',
  });
  const output = `${result.stdout ?? ''}${result.stderr ?? ''}`.trim();
  if (result.status === 0) {
    console.log(`e2e databases cleaned up:\n${output}`);
  } else {
    console.warn(`e2e database cleanup did not finish (exit ${result.status}):\n${output}`);
  }
}
