import { trTR } from "@clerk/localizations/tr-TR";

// The SDK's combined sign-in screen falls back to English for this key in 4.24.7.
export const turkishClerk = {
  ...trTR,
  signIn: {
    ...trTR.signIn,
    start: {
      ...trTR.signIn?.start,
      titleCombined: "{{applicationName}} ile devam edin",
    },
  },
};
