/** Validation and strength hints for the change-password form. Pure, so it is tested alone. */

export const MIN_PASSWORD_LENGTH = 8;

export interface PasswordValues {
  current: string;
  next: string;
  confirm: string;
}

export type PasswordErrors = Partial<Record<keyof PasswordValues, string>>;

export function validatePasswordForm(values: PasswordValues): PasswordErrors {
  const errors: PasswordErrors = {};
  if (!values.current) errors.current = 'Enter your current password.';

  if (!values.next) {
    errors.next = 'Choose a new password.';
  } else if (values.next.length < MIN_PASSWORD_LENGTH) {
    errors.next = `Use at least ${MIN_PASSWORD_LENGTH} characters.`;
  } else if (values.current && values.next === values.current) {
    errors.next = 'Choose a password different from your current one.';
  }

  if (!values.confirm) {
    errors.confirm = 'Type the new password again.';
  } else if (values.next && values.confirm !== values.next) {
    errors.confirm = 'The two passwords do not match.';
  }
  return errors;
}

export interface Strength {
  /** 0 (empty) to 4. */
  score: 0 | 1 | 2 | 3 | 4;
  label: string;
}

/**
 * A rough, honest strength hint: length matters most, then variety. It does not
 * replace the server's rules (minimum length, a list of common passwords), it
 * just helps someone pick a better one.
 */
export function passwordStrength(value: string): Strength {
  if (!value) return { score: 0, label: '' };
  let points = 0;
  if (value.length >= MIN_PASSWORD_LENGTH) points += 1;
  if (value.length >= 12) points += 1;
  if (value.length >= 16) points += 1;
  const classes = [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((re) => re.test(value)).length;
  if (classes >= 3) points += 1;
  if (value.length < MIN_PASSWORD_LENGTH) points = Math.min(points, 1);
  const score = Math.max(1, Math.min(4, points)) as Strength['score'];
  return { score, label: ['', 'Weak', 'Fair', 'Good', 'Strong'][score] };
}

/** Where a server error belongs, by what it says. */
export function fieldForServerError(status: number | undefined): keyof PasswordValues | 'form' {
  if (status === 401) return 'current';
  if (status === 400) return 'next';
  return 'form';
}
