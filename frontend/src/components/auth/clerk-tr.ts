import { trTR } from "@clerk/localizations/tr-TR";

// Fill sign-in and sign-up strings that fall back to English in 4.24.7.
export const turkishClerk = {
  ...trTR,
  formFieldInputPlaceholder__signUpPassword: "Bir şifre oluşturun",
  signIn: {
    ...trTR.signIn,
    start: {
      ...trTR.signIn?.start,
      titleCombined: "{{applicationName}} ile devam edin",
    },
  },
};
