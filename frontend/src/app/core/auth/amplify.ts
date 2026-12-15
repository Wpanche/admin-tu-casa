/**
 * Lo que la app usa de Amplify, en un módulo propio que `cliente-cognito.ts` importa en diferido.
 * Importar `aws-amplify/auth` entero de forma dinámica conservaría todas sus funciones; con este
 * puente el empaquetador solo incluye las que aparecen aquí.
 */
export { Amplify } from 'aws-amplify';
export {
  confirmResetPassword,
  confirmSignIn,
  confirmUserAttribute,
  fetchAuthSession,
  fetchMFAPreference,
  resetPassword,
  setUpTOTP,
  signIn,
  signOut,
  updateMFAPreference,
  updatePassword,
  updateUserAttribute,
  verifyTOTPSetup,
} from 'aws-amplify/auth';
