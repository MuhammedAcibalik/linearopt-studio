import type { ComponentProps, CSSProperties } from "react";
import { Toaster as Sonner, toast } from "sonner";

const style = {
  "--normal-bg": "var(--color-card)",
  "--normal-text": "var(--color-foreground)",
  "--normal-border": "var(--color-border)",
  "--border-radius": "var(--radius)",
} as CSSProperties;

const Toaster = (props: ComponentProps<typeof Sonner>) => <Sonner theme="light" style={style} {...props} />;

export { Toaster, toast };
