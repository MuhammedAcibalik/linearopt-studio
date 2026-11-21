import type { ReactNode } from "react";
import { useI18n } from "@/lib/i18n";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "./ui/dialog";

export default function MobileNavigation({ children, close, restoreFocus }: {
  children: ReactNode;
  close: () => void;
  restoreFocus: () => void;
}) {
  const { lang } = useI18n();
  return (
    <Dialog open onOpenChange={(open) => { if (!open) close(); }}>
      <DialogContent className="mobile-menu" onCloseAutoFocus={(event) => { event.preventDefault(); restoreFocus(); }}>
        <DialogTitle className="sr-only">{lang === "tr" ? "Ana gezinme" : "Main navigation"}</DialogTitle>
        <DialogDescription className="sr-only">{lang === "tr" ? "Bir bölüm seçin." : "Choose a section."}</DialogDescription>
        {children}
      </DialogContent>
    </Dialog>
  );
}
